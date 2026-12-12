"""P6-06 pause / resume / cancel and the tenant emergency stop (FR-GOV-006, spec line 497)."""

import uuid

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.modules.conversations.models import Message
from app.modules.orchestration import runner
from app.modules.orchestration.models import SimulatedMessage, Task
from tests.conftest import add_member, register
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _count_messages(engine: Engine) -> int:
    with Session(engine) as db:
        sim = len(db.scalars(select(SimulatedMessage)).all())
        return sim + len(db.scalars(select(Message).where(Message.direction == "out")).all())


def _control(s, run_id: str, action: str):  # type: ignore[no-untyped-def]
    return s["c"].post(f"/api/v1/agent-runs/{run_id}/{action}", headers=s["h"])


def _stop(s, active: bool, reason: str = "Pausing all agents for a check"):  # type: ignore[no-untyped-def]
    return s["c"].post(
        "/api/v1/governance/emergency-stop",
        headers=s["h"],
        json={"active": active, "reason": reason},
    )


def _waiting_outreach(s, engine: Engine) -> str:  # type: ignore[no-untyped-def]
    a = agent(s, "outreach", preset="supervised")
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(engine, uuid.UUID(run_id))
    assert run(s, run_id)["status"] == "waiting_approval"
    return run_id


def test_pause_then_resume_completes(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = start(s, agent(s, "research")).json()["data"]["id"]
    r = _control(s, run_id, "pause")
    assert r.status_code == 200 and r.json()["data"]["status"] == "paused"
    assert r.json()["data"]["pause_reason"] == "manual"
    with Session(clean_db) as db:
        statuses = {t.status for t in db.scalars(select(Task)).all()}
        assert statuses == {"cancelled"}
    assert runner.advance(clean_db, uuid.UUID(run_id)) == "paused"
    r = _control(s, run_id, "resume")
    assert r.status_code == 200 and r.json()["data"]["status"] == "queued"
    assert runner.advance(clean_db, uuid.UUID(run_id)) == "completed"
    kinds = [x["kind"] for x in run(s, run_id)["steps"]]
    assert kinds[0] == "paused" and "resumed" in kinds and kinds[-1] == "completed"
    assert _control(s, run_id, "resume").json()["error"]["code"] == "RUN_FINISHED"


def test_cancel_cancels_pending_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = _waiting_outreach(s, clean_db)
    ap = run(s, run_id)["pending_approval"]
    r = _control(s, run_id, "cancel")
    assert r.status_code == 200 and r.json()["data"]["status"] == "cancelled"
    got = s["c"].get(f"/api/v1/approvals/{ap['id']}", headers=s["h"]).json()["data"]
    assert got["status"] == "cancelled"
    r = s["c"].post(
        f"/api/v1/approvals/{ap['id']}/approve",
        headers=s["h"],
        json={"payload_hash": ap["payload_hash"]},
    )
    assert r.status_code == 409
    again = _control(s, run_id, "cancel")
    assert again.status_code == 409 and again.json()["error"]["code"] == "RUN_FINISHED"
    runner.advance(clean_db, uuid.UUID(run_id))
    assert _count_messages(clean_db) == 0


def test_emergency_stop_pauses_runs_and_blocks_new_ones(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    research = agent(s, "research")
    queued = start(s, research).json()["data"]["id"]
    waiting = _waiting_outreach(s, clean_db)
    r = _stop(s, True)
    assert r.status_code == 200, r.text
    state = r.json()["data"]
    assert state["active"] is True and state["reason"] == "Pausing all agents for a check"
    assert state["changed_by"] == s["user"]["id"] and state["paused_runs"] == 2
    for run_id in (queued, waiting):
        out = run(s, run_id)
        assert (out["status"], out["pause_reason"]) == ("paused", "emergency_stop")
    blocked = start(s, research)
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "EMERGENCY_STOP_ACTIVE"
    resumed = _control(s, queued, "resume")
    assert resumed.status_code == 409 and resumed.json()["error"]["code"] == "EMERGENCY_STOP_ACTIVE"
    got = s["c"].get("/api/v1/governance/emergency-stop", headers=s["h"]).json()["data"]
    assert got["active"] is True and len(got["history"]) == 1
    # lifting the stop does not restart anything by itself
    assert _stop(s, False, "Check finished").json()["data"]["active"] is False
    assert run(s, queued)["status"] == "paused"
    assert _control(s, queued, "resume").status_code == 200
    assert runner.advance(clean_db, uuid.UUID(queued)) == "completed"


def test_emergency_stop_keeps_read_only_access(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    research = agent(s, "research")
    outreach = agent(s, "outreach", preset="advanced")
    assert _stop(s, True).status_code == 200
    r = s["c"].post(
        "/api/v1/knowledge/search",
        headers=s["h"],
        json={"query": "pricing", "agent_id": research["id"]},
    )
    assert r.status_code == 200, r.text

    def ev(a, tool):  # type: ignore[no-untyped-def]
        r = s["c"].post(
            "/api/v1/governance/evaluate",
            headers=s["h"],
            json={"agent_id": a["id"], "tool_name": tool},
        )
        return r.json()["data"]

    assert ev(research, "knowledge.search")["outcome"] == "ALLOW"
    denied = ev(outreach, "email.send")
    assert (denied["outcome"], denied["reason_codes"]) == ("DENY", ["KILL_SWITCH"])
    assert s["c"].get("/api/v1/leads", headers=s["h"]).status_code == 200


def test_approval_during_emergency_stop_does_not_execute(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = _waiting_outreach(s, clean_db)
    ap = run(s, run_id)["pending_approval"]
    assert _stop(s, True).status_code == 200
    r = s["c"].post(
        f"/api/v1/approvals/{ap['id']}/approve",
        headers=s["h"],
        json={"payload_hash": ap["payload_hash"]},
    )
    assert r.status_code == 200
    assert runner.advance(clean_db, uuid.UUID(run_id)) == "paused"
    assert _count_messages(clean_db) == 0
    _stop(s, False, "All clear now")
    assert _control(s, run_id, "resume").status_code == 200
    assert runner.advance(clean_db, uuid.UUID(run_id)) == "completed"
    assert _count_messages(clean_db) == 1


def test_runner_pauses_on_kill_switch_it_meets(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    """Defence in depth: a stop that lands mid-run pauses the run at its next side effect."""
    s = setup(api)
    a = agent(s, "outreach", preset="autonomous")
    run_id = start(s, a).json()["data"]["id"]
    with clean_db.begin() as conn:  # the stop row appears without the API pausing anything
        conn.execute(
            text(
                "INSERT INTO emergency_stops (tenant_id, active, reason) VALUES (:t, true, 'race')"
            ),
            {"t": s["tenant"]["id"]},
        )
    assert runner.advance(clean_db, uuid.UUID(run_id)) == "paused"
    out = run(s, run_id)
    assert out["pause_reason"] == "emergency_stop" and out["error_code"] is None
    assert [x["tool_name"] for x in out["steps"] if x["kind"] == "tool_result"] == [
        "lead.read",
        "knowledge.search",
    ]
    assert _count_messages(clean_db) == 0


def test_only_owner_admin_toggle_stop(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    manager = api()
    u = register(manager, "manager@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_manager")
    r = manager.post(
        "/api/v1/governance/emergency-stop",
        headers=s["h"],
        json={"active": True, "reason": "Stop now please"},
    )
    assert r.status_code == 403
    assert manager.get("/api/v1/governance/emergency-stop", headers=s["h"]).status_code == 200
    short = _stop(s, True, "no")
    assert short.status_code == 422 and short.json()["error"]["code"] == "REASON_REQUIRED"


def test_analyst_cannot_control_runs(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = start(s, agent(s, "research")).json()["data"]["id"]
    analyst = api()
    u = register(analyst, "analyst@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "analyst")
    assert analyst.post(f"/api/v1/agent-runs/{run_id}/pause", headers=s["h"]).status_code == 403
