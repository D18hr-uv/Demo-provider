"""P7 final-review fixes: reconcile-before-anything, takeover stops agents, replies stop pending
follow-ups, sender aliases, chat under emergency stop, idempotent handoff, opt-out rights."""

import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.adapters.channels import AdapterError, OutboundMessage, ProviderResult
from app.modules.conversations import chat, dispatcher, inbound, suppression
from app.modules.conversations.models import CommunicationAttempt, Conversation, Message
from app.modules.crm.models import Contact
from app.modules.orchestration import runner
from app.modules.orchestration.models import ApprovalRequest
from tests.conftest import add_member, register
from tests.conversation_helpers import queue_message, row
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


class Flaky:
    """Accepts the message, then the connection drops (timeout after DATA)."""

    mode = "LOCAL"

    def __init__(self) -> None:
        self.sent: list[OutboundMessage] = []
        self.drop = True

    def send(self, msg: OutboundMessage) -> ProviderResult:
        self.sent.append(msg)
        if self.drop:
            raise AdapterError("timeout after DATA")
        return ProviderResult("submitted", msg.message_id)

    def find(self, message_id: str) -> bool:
        return any(m.message_id == message_id for m in self.sent)


def test_unknown_outcome_is_reconciled_not_resent(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    fake = Flaky()
    with pytest.raises(AdapterError):
        dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake)
    assert row(clean_db, CommunicationAttempt, q["attempt"]).status == "submitting"
    fake.drop = False
    assert dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake) == "submitted"
    assert len(fake.sent) == 1
    assert row(clean_db, Message, q["message"]).status == "delivered"


def test_sent_before_crash_beats_later_opt_out(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    with Session(clean_db) as db, db.begin():
        att = db.get(CommunicationAttempt, q["attempt"])
        assert att is not None
        att.status = "submitting"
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

    class Found(Flaky):
        def find(self, message_id: str) -> bool:
            return True

    assert dispatcher.dispatch(clean_db, q["attempt"], lambda ch: Found()) == "submitted"
    assert row(clean_db, Message, q["message"]).status == "delivered"


def test_take_over_cancels_and_blocks_agent_email(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s, sender_type="agent")
    r = s["c"].patch(
        f"/api/v1/conversations/{q['conversation']}", headers=s["h"], json={"handling": "human"}
    )
    assert r.status_code == 200
    m = row(clean_db, Message, q["message"])
    assert (m.status, m.error_code) == ("cancelled", "TAKEN_OVER")
    a = agent(s, "outreach", preset="autonomous")
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(clean_db, uuid.UUID(run_id))
    result = [x for x in run(s, run_id)["steps"] if x["kind"] == "tool_result"][-1]
    assert result["data"]["output"] == {"status": "blocked", "reason_codes": ["TAKEN_OVER"]}
    # A person can still write.
    r = s["c"].post(
        f"/api/v1/conversations/{q['conversation']}/messages",
        headers=s["h"],
        json={"subject": "Hi", "body": "Personal note"},
    )
    assert r.status_code == 201


def test_dispatcher_blocks_agent_message_after_takeover(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s, sender_type="agent")
    with Session(clean_db) as db, db.begin():
        conv = db.get(Conversation, q["conversation"])
        assert conv is not None
        conv.handling = "human"  # set directly, as if cancellation raced the claim
    fake = Flaky()
    assert dispatcher.dispatch(clean_db, q["attempt"], lambda ch: fake) == "cancelled"
    assert fake.sent == []


def _sent_conv(engine: Engine, s: dict[str, Any]) -> dict[str, Any]:
    q = queue_message(engine, s)
    with Session(engine) as db, db.begin():
        m = db.get(Message, q["message"])
        assert m is not None
        m.status, m.provider_ref = "delivered", "<sent-1@aisw.local>"
        conv = db.get(Conversation, q["conversation"])
        assert conv is not None
        return {**q, "token": conv.reply_token}


def _reply(engine: Engine, s: dict[str, Any], token: str, text: str, sender: str | None = None):  # type: ignore[no-untyped-def]
    from app.core.config import get_settings

    event = inbound.InboundEmail(
        event_id=uuid.uuid4().hex,
        from_address=sender or s["lead"]["contact"]["email"],
        to_address=f"reply+{token}@{get_settings().reply_domain}",
        subject="Re: Hello",
        text=text,
        in_reply_to="<sent-1@aisw.local>",
    )
    with Session(engine) as db, db.begin():
        return inbound.ingest_email(db, event, datetime.now(UTC))


def test_reply_cancels_pending_follow_up_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent_conv(clean_db, s)
    a = agent(s, "outreach", preset="supervised")
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(clean_db, uuid.UUID(run_id))
    assert run(s, run_id)["status"] == "waiting_approval"
    _reply(clean_db, s, q["token"], "Yes, let's talk")
    with Session(clean_db) as db:
        ap = db.scalars(select(ApprovalRequest)).one()
    assert ap.status == "cancelled" and ap.reason == "Prospect replied."


def test_display_name_sender_matches(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent_conv(clean_db, s)
    sender = f"Aarav Mehta <{s['lead']['contact']['email'].upper()}>"
    assert _reply(clean_db, s, q["token"], "Sounds good", sender).status == "processed"


def test_opt_out_from_another_address_still_suppresses(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent_conv(clean_db, s)
    r = _reply(clean_db, s, q["token"], "Please unsubscribe me", "alias@kestrel.example")
    assert r.status == "processed" and r.intent == "opt_out"
    c = s["c"].get(f"/api/v1/conversations/{q['conversation']}", headers=s["h"]).json()["data"]
    assert c["suppressed"] is True


def test_reply_from_another_address_needs_a_person(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent_conv(clean_db, s)
    _reply(clean_db, s, q["token"], "Sounds good", "colleague@kestrel.example")
    assert row(clean_db, Conversation, q["conversation"]).status == "needs_human"


def _chat(api, s: dict[str, Any]) -> tuple[Any, str, str]:  # type: ignore[no-untyped-def]
    w = (
        s["c"]
        .put(
            f"/api/v1/businesses/{s['business']['id']}/chat-widget",
            headers=s["h"],
            json={"enabled": True},
        )
        .json()["data"]
    )
    visitor = api()
    sess = visitor.post(f"/api/v1/public/chat/{w['widget_key']}/sessions").json()["data"]
    return visitor, w["widget_key"], sess["session_token"]


def test_chat_assistant_stops_under_emergency_stop(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    visitor, key, token = _chat(api, s)
    r = s["c"].post(
        "/api/v1/governance/emergency-stop",
        headers=s["h"],
        json={"active": True, "reason": "Checking an incident"},
    )
    assert r.status_code == 200, r.text
    msgs = visitor.post(
        f"/api/v1/public/chat/{key}/messages",
        headers={"X-Chat-Session": token},
        json={"text": "What does it cost?"},
    ).json()["data"]
    assert msgs[-1]["body"] == chat.PAUSED and msgs[-1]["sender_type"] == "system"


def test_handoff_is_idempotent(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    visitor, key, token = _chat(api, s)
    for _ in range(3):
        r = visitor.post(
            f"/api/v1/public/chat/{key}/handoff", headers={"X-Chat-Session": token}, json={}
        )
        assert r.status_code == 200
    with Session(clean_db) as db:
        n = db.scalars(select(Message).where(Message.sender_type == "system")).all()
    assert len(n) == 1


def test_sales_member_can_record_opt_out(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    c2 = api()
    u = register(c2, "m@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_member")
    r = c2.post(
        "/api/v1/suppression", headers=s["h"], json={"lead_id": s["lead"]["id"], "reason": "manual"}
    )
    assert r.status_code == 201
