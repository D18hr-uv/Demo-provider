"""P7-07 suppression: atomic opt-out, queued sends cancelled, approvals cancelled, scoped."""

import uuid

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.conversations import suppression
from app.modules.conversations.models import CommunicationAttempt, Message, SuppressionRecord
from app.modules.crm.models import Activity, Contact
from app.modules.orchestration import runner
from app.modules.orchestration.models import AgentRun, ApprovalRequest, Task
from tests.conversation_helpers import queue_message, row
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _suppress(engine: Engine, s: dict, reason: str = "opt_out") -> int:  # type: ignore[type-arg]
    with Session(engine) as db, db.begin():
        contact = db.get(Contact, uuid.UUID(s["lead"]["contact"]["id"]))
        assert contact is not None
        return suppression.suppress_contact(
            db, uuid.UUID(s["tenant"]["id"]), contact, reason, "api"
        )


def _is(engine: Engine, s: dict, channel: str) -> bool:  # type: ignore[type-arg]
    with Session(engine) as db:
        contact = db.get(Contact, uuid.UUID(s["lead"]["contact"]["id"]))
        assert contact is not None
        keys = suppression.contact_keys(contact)
        return suppression.is_suppressed(db, uuid.UUID(s["tenant"]["id"]), channel, keys)


def test_suppress_contact_is_idempotent(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    assert _suppress(clean_db, s) == 2  # email + contact key (no phone)
    assert _suppress(clean_db, s) == 0
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(SuppressionRecord)) == 2
        acts = db.scalars(select(Activity.activity_type)).all()
    assert acts.count("contact.opted_out") == 1  # only the first opt-out is a timeline event


def test_opt_out_cancels_queued_sends(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = queue_message(clean_db, s)
    _suppress(clean_db, s)
    assert row(clean_db, Message, q["message"]).status == "cancelled"
    att = row(clean_db, CommunicationAttempt, q["attempt"])
    assert att.status == "cancelled" and att.error_code == "SUPPRESSED"
    assert row(clean_db, Task, q["task"]).status == "cancelled"


def test_opt_out_cancels_pending_email_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "outreach", preset="supervised")
    run_id = uuid.UUID(start(s, a).json()["data"]["id"])
    runner.advance(clean_db, run_id)
    assert run(s, str(run_id))["status"] == "waiting_approval"
    _suppress(clean_db, s)
    with Session(clean_db) as db:
        statuses = db.scalars(select(ApprovalRequest.status)).all()
        r = db.get(AgentRun, run_id)
        assert r is not None
        assert r.status == "queued"  # re-queued so the run moves past the cancelled action
    assert statuses == ["cancelled"]
    runner.advance(clean_db, run_id)
    assert run(s, str(run_id))["status"] == "completed"


def test_is_suppressed_channel_scope(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    tid = uuid.UUID(s["tenant"]["id"])
    email = s["lead"]["contact"]["email"]
    with Session(clean_db) as db, db.begin():
        suppression.suppress_address(db, tid, email, "email", "manual", "api")
    assert _is(clean_db, s, "email") is True
    assert _is(clean_db, s, "sms") is False
    _suppress(clean_db, s)
    assert _is(clean_db, s, "sms") is True


def test_suppression_is_tenant_scoped(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = setup(api, "a@x.test")
    b = setup(api, "b@x.test")  # same lead email in another tenant
    _suppress(clean_db, a)
    assert _is(clean_db, a, "email") is True
    assert _is(clean_db, b, "email") is False
