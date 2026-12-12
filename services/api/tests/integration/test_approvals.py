"""P6-05 approvals: bound to the exact payload, expiring, re-checked before the action runs."""

import uuid
from datetime import timedelta

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import Message
from app.modules.orchestration import approvals, runner
from tests.conftest import add_member, register
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _messages(engine: Engine) -> list[Message]:
    with Session(engine) as db:
        rows = list(db.scalars(select(Message).where(Message.direction == "out")).all())
        for r in rows:
            db.expunge(r)
        return rows


def _outreach(api, engine: Engine, preset: str = "supervised"):  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "outreach", preset=preset)
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(engine, uuid.UUID(run_id))
    return s, a, run_id


def _approve(s, approval: dict, payload_hash: str | None = None):  # type: ignore[no-untyped-def]
    return s["c"].post(
        f"/api/v1/approvals/{approval['id']}/approve",
        headers=s["h"],
        json={"payload_hash": payload_hash or approval["payload_hash"]},
    )


def test_outreach_run_waits_for_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    out = run(s, run_id)
    assert out["status"] == "waiting_approval"
    ap = out["pending_approval"]
    assert ap["tool_name"] == "email.send" and ap["status"] == "pending"
    assert ap["provider_mode"] == "LOCAL" and ap["risk_class"] == "external_side_effect"
    assert ap["input"]["to"] == "aarav@kestrel-logistics.example"
    assert ap["input"]["subject"] == "Northstar Flow for Kestrel Logistics"
    assert "{evidence}" not in ap["input"]["body"]
    assert ap["policy"]["outcome"] == "REQUIRE_APPROVAL"
    assert ap["policy"]["reason_codes"] == ["APPROVAL_REQUIRED"]
    assert len(ap["payload_hash"]) == 64
    requested = ap["requested_at"]
    assert ap["expires_at"] > requested
    assert ap["agent_name"] and ap["lead_name"] == "Aarav Mehta"
    listed = s["c"].get("/api/v1/approvals", headers=s["h"]).json()["data"]
    assert [x["id"] for x in listed] == [ap["id"]]
    assert _messages(clean_db) == []
    # waiting is stable: another pass neither sends nor asks twice
    runner.advance(clean_db, uuid.UUID(run_id))
    again = run(s, run_id)
    assert [x["kind"] for x in again["steps"]].count("approval_requested") == 1
    assert _messages(clean_db) == []


def test_approved_action_runs_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    r = _approve(s, ap)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "approved"
    assert run(s, run_id)["status"] == "queued"
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "completed", out
    assert "approval_decided" in [x["kind"] for x in out["steps"]]
    msgs = _messages(clean_db)
    assert len(msgs) == 1 and msgs[0].subject == ap["input"]["subject"]
    again = _approve(s, ap)
    assert again.status_code == 409 and again.json()["error"]["code"] == "APPROVAL_NOT_PENDING"
    runner.advance(clean_db, uuid.UUID(run_id))
    assert len(_messages(clean_db)) == 1


def test_changed_payload_is_rejected(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    old = run(s, run_id)["pending_approval"]
    r = s["c"].post(
        f"/api/v1/approvals/{old['id']}/revise",
        headers=s["h"],
        json={"changes": {"subject": "Quick question about approvals"}},
    )
    assert r.status_code == 201, r.text
    new = r.json()["data"]
    assert new["status"] == "pending" and new["supersedes_id"] == old["id"]
    assert new["payload_hash"] != old["payload_hash"]
    assert new["input"]["subject"] == "Quick question about approvals"
    assert new["input"]["body"] == old["input"]["body"]
    stale = _approve(s, old)
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "APPROVAL_NOT_PENDING"
    changed = _approve(s, new, payload_hash=old["payload_hash"])
    assert changed.status_code == 409
    assert changed.json()["error"]["code"] == "APPROVAL_PAYLOAD_CHANGED"
    assert _approve(s, new).status_code == 200
    runner.advance(clean_db, uuid.UUID(run_id))
    msgs = _messages(clean_db)
    assert [m.subject for m in msgs] == ["Quick question about approvals"]


def test_revise_cannot_change_recipient_or_break_schema(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    url = f"/api/v1/approvals/{ap['id']}/revise"
    r = s["c"].post(url, headers=s["h"], json={"changes": {"to": "someone@else.example"}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "FIELD_LOCKED"
    r = s["c"].post(url, headers=s["h"], json={"changes": {"subject": ""}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_TOOL_INPUT"


def test_expired_approval_is_rejected(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    later = approvals.now() + approvals.APPROVAL_TTL + timedelta(minutes=1)
    monkeypatch.setattr(approvals, "now", lambda: later)
    r = _approve(s, ap)
    assert r.status_code == 409 and r.json()["error"]["code"] == "APPROVAL_EXPIRED"
    got = s["c"].get(f"/api/v1/approvals/{ap['id']}", headers=s["h"]).json()["data"]
    assert got["status"] == "expired"
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "completed"
    assert [x for x in out["steps"] if x["kind"] == "skipped"][0]["tool_name"] == "email.send"
    assert _messages(clean_db) == []


def test_approval_that_expires_before_execution_does_not_run(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    assert _approve(s, ap).status_code == 200
    later = approvals.now() + approvals.APPROVAL_TTL + timedelta(minutes=1)
    monkeypatch.setattr(approvals, "now", lambda: later)
    runner.advance(clean_db, uuid.UUID(run_id))
    assert _messages(clean_db) == []
    assert run(s, run_id)["status"] == "completed"


def test_rejected_approval_skips_the_action(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    url = f"/api/v1/approvals/{ap['id']}/reject"
    short = s["c"].post(url, headers=s["h"], json={"reason": "no"})
    assert short.status_code == 422 and short.json()["error"]["code"] == "REASON_REQUIRED"
    r = s["c"].post(url, headers=s["h"], json={"reason": "Not the right time for them"})
    assert r.status_code == 200 and r.json()["data"]["status"] == "rejected"
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "completed"
    assert "skipped" in [x["kind"] for x in out["steps"]]
    assert _messages(clean_db) == []


def test_policy_rechecked_after_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, a, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    assert _approve(s, ap).status_code == 200
    s["c"].put(
        f"/api/v1/agents/{a['id']}/grants",
        headers=s["h"],
        json={"grants": [{"tool_name": "lead.read"}, {"tool_name": "knowledge.search"}]},
    )
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "failed" and out["error_code"] == "POLICY_DENIED"
    assert _messages(clean_db) == []


def test_agent_change_invalidates_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, a, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    assert _approve(s, ap).status_code == 200
    r = s["c"].patch(f"/api/v1/agents/{a['id']}", headers=s["h"], json={"objective": "Changed"})
    assert r.status_code == 200
    runner.advance(clean_db, uuid.UUID(run_id))
    out = run(s, run_id)
    assert out["status"] == "waiting_approval"
    assert out["pending_approval"]["id"] != ap["id"]
    old = s["c"].get(f"/api/v1/approvals/{ap['id']}", headers=s["h"]).json()["data"]
    assert old["status"] == "invalidated"
    assert _messages(clean_db) == []


def test_only_approvers_decide(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    member = api()
    u = register(member, "member@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_member")
    r = member.post(
        f"/api/v1/approvals/{ap['id']}/approve",
        headers=s["h"],
        json={"payload_hash": ap["payload_hash"]},
    )
    assert r.status_code == 403
    assert member.get("/api/v1/approvals", headers=s["h"]).status_code == 200
    approver = api()
    u2 = register(approver, "approver@x.test")
    add_member(clean_db, s["tenant"]["id"], u2["id"], "approver")
    r = approver.post(
        f"/api/v1/approvals/{ap['id']}/approve",
        headers=s["h"],
        json={"payload_hash": ap["payload_hash"]},
    )
    assert r.status_code == 200 and r.json()["data"]["decided_by"] == u2["id"]


def test_approvals_are_tenant_scoped(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db)
    ap = run(s, run_id)["pending_approval"]
    other = setup(api, "other@x.test")
    assert other["c"].get(f"/api/v1/approvals/{ap['id']}", headers=other["h"]).status_code == 404
    assert other["c"].get("/api/v1/approvals", headers=other["h"]).json()["data"] == []
    r = other["c"].post(
        f"/api/v1/approvals/{ap['id']}/approve",
        headers=other["h"],
        json={"payload_hash": ap["payload_hash"]},
    )
    assert r.status_code == 404


def test_autonomous_agent_sends_without_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, _, run_id = _outreach(api, clean_db, preset="autonomous")
    assert run(s, run_id)["status"] == "completed"
    assert len(_messages(clean_db)) == 1
    with Session(clean_db) as db:
        from app.modules.orchestration.models import ApprovalRequest

        assert db.scalar(select(func.count()).select_from(ApprovalRequest)) == 0
