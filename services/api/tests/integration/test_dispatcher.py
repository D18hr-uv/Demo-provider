"""P7-04 dispatcher: re-check before the side effect, idempotent Message-ID, reconcile, retry."""

import uuid

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.adapters.channels import AdapterError, OutboundMessage, ProviderResult
from app.modules.conversations import dispatcher, suppression
from app.modules.conversations.models import CommunicationAttempt, Message
from app.modules.crm.models import Activity, Contact
from app.modules.orchestration import worker
from app.modules.orchestration.models import Task
from tests.conversation_helpers import queue_message, row
from tests.orchestration_helpers import setup


class Fake:
    mode = "LOCAL"

    def __init__(self, found: bool = False, fail: bool = False) -> None:
        self.sent: list[OutboundMessage] = []
        self.found, self.fail = found, fail

    def send(self, msg: OutboundMessage) -> ProviderResult:
        if self.fail:
            raise AdapterError("down")
        self.sent.append(msg)
        return ProviderResult("submitted", msg.message_id)

    def find(self, message_id: str) -> bool:
        return self.found or any(m.message_id == message_id for m in self.sent)


def test_dispatch_marks_delivered_and_writes_timeline(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    fake = Fake()
    assert dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake) == "submitted"
    assert len(fake.sent) == 1
    sent = fake.sent[0]
    assert sent.to == s["lead"]["contact"]["email"]
    assert sent.message_id == f"<{q['attempt']}@aisw.local>"
    assert sent.reply_to.startswith("reply+") and sent.reply_to.endswith("@replies.aisw.local")
    m = row(clean_db, Message, q["message"])
    assert m.status == "delivered" and m.provider_ref == sent.message_id
    assert m.sent_at is not None and m.delivered_at is not None
    with Session(clean_db) as db:
        acts = db.scalars(select(Activity).where(Activity.activity_type == "message.sent")).all()
    assert len(acts) == 1 and "LOCAL" in acts[0].summary
    # A second dispatch of the same attempt never sends again.
    assert dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake) == "submitted"
    assert len(fake.sent) == 1


def test_dispatch_rechecks_suppression_before_send(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    # Opt-out written directly (bypassing cancel_outbound) — as if it raced the claim.
    with Session(clean_db) as db, db.begin():
        contact = db.get(Contact, uuid.UUID(s["lead"]["contact"]["id"]))
        assert contact is not None
        db.add(
            suppression.SuppressionRecord(
                tenant_id=uuid.UUID(s["tenant"]["id"]),
                subject_match_key=suppression.match_key(contact.email_norm or ""),
                channel="all",
                reason="opt_out",
                source="reply",
            )
        )
    fake = Fake()
    assert dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake) == "cancelled"
    assert fake.sent == []
    m = row(clean_db, Message, q["message"])
    assert (m.status, m.error_code) == ("cancelled", "SUPPRESSED")


def test_crash_after_submit_reconciles_without_resend(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    with Session(clean_db) as db, db.begin():
        att = db.get(CommunicationAttempt, q["attempt"])
        assert att is not None
        att.status, att.tries = "submitting", 1  # worker died after SMTP accepted it
    fake = Fake(found=True)
    assert dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake) == "submitted"
    assert fake.sent == []
    assert row(clean_db, Message, q["message"]).status == "delivered"


def test_crash_before_submit_sends_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    with Session(clean_db) as db, db.begin():
        att = db.get(CommunicationAttempt, q["attempt"])
        assert att is not None
        att.status = "submitting"
    fake = Fake(found=False)
    dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake)
    assert len(fake.sent) == 1


def test_adapter_error_retries_then_fails(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    fake = Fake(fail=True)
    monkeypatch.setattr(dispatcher, "default_adapter", lambda ch: fake)
    from datetime import timedelta

    now = worker.tasks.utcnow()
    for i in range(4):
        worker.run_pending(clean_db, now + timedelta(minutes=10 * i))
    assert row(clean_db, Task, q["task"]).status == "failed"
    m = row(clean_db, Message, q["message"])
    assert (m.status, m.error_code) == ("failed", "SEND_FAILED")


def test_simulated_channel_dispatch_never_touches_network(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s, channel="whatsapp", to="+919800000000")
    assert dispatcher.dispatch(clean_db, q["attempt"]) == "submitted"
    m = row(clean_db, Message, q["message"])
    assert m.status == "simulated" and m.provider_ref.startswith("sim-whatsapp-")
    with Session(clean_db) as db:
        act = db.scalars(
            select(Activity).where(Activity.activity_type == "message.simulated")
        ).one()
    assert "SIMULATED" in act.summary
