"""P7: agent email.send goes through the governed send pipeline (LOCAL Mailpit, not SIMULATED)."""

import uuid

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.conversations import suppression
from app.modules.conversations.models import CommunicationAttempt, Message
from app.modules.crm.models import Contact
from app.modules.orchestration import runner
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _suppress(engine: Engine, s: dict) -> None:  # type: ignore[type-arg]
    with Session(engine) as db, db.begin():
        contact = db.get(Contact, uuid.UUID(s["lead"]["contact"]["id"]))
        assert contact is not None
        suppression.suppress_contact(db, uuid.UUID(s["tenant"]["id"]), contact, "opt_out", "api")


def _outbound(engine: Engine) -> list[Message]:
    with Session(engine) as db:
        rows = list(db.scalars(select(Message).where(Message.direction == "out")))
        for r in rows:
            db.expunge(r)
        return rows


def test_autonomous_agent_email_queues_local_message(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "outreach", preset="autonomous")
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "completed", out
    result = [x for x in out["steps"] if x["kind"] == "tool_result"][-1]
    assert result["data"]["provider_mode"] == "LOCAL"
    assert result["data"]["output"]["status"] == "queued"
    msgs = _outbound(clean_db)
    assert len(msgs) == 1
    m = msgs[0]
    assert (m.sender_type, m.run_id, m.provider_mode) == ("agent", uuid.UUID(run_id), "LOCAL")
    assert "Reply STOP to opt out" in m.body
    with Session(clean_db) as db:
        att = db.scalars(select(CommunicationAttempt)).one()
    assert att.recipient == s["lead"]["contact"]["email"] and att.status == "queued"


def test_agent_email_to_suppressed_address_denied(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "outreach", preset="autonomous")
    _suppress(clean_db, s)
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "completed", out  # an opt-out is an outcome, not an agent failure
    policy = [x for x in out["steps"] if x["kind"] == "policy"][-1]
    assert policy["data"]["reason_codes"] == ["SUPPRESSED"]
    skipped = [x for x in out["steps"] if x["kind"] == "skipped"]
    assert len(skipped) == 1 and "opted out" in skipped[0]["summary"]
    assert _outbound(clean_db) == []


def test_approved_email_blocked_by_later_opt_out(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "outreach", preset="supervised")
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(clean_db, uuid.UUID(run_id))
    ap = run(s, run_id)["pending_approval"]
    r = s["c"].post(
        f"/api/v1/approvals/{ap['id']}/approve",
        headers=s["h"],
        json={"payload_hash": ap["payload_hash"]},
    )
    assert r.status_code == 200
    _suppress(clean_db, s)  # opt-out lands after approval, before the action runs
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "completed"
    assert [x["kind"] for x in out["steps"]].count("skipped") == 1
    assert _outbound(clean_db) == []
