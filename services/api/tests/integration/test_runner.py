"""P6-03 runner: every tool call is policy-checked and recorded; read-only runs complete."""

import uuid

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.crm.models import Activity
from app.modules.governance.models import PolicyDecision
from app.modules.orchestration import planner, runner
from app.modules.orchestration.models import ToolExecution
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _run(s, a, engine: Engine) -> dict:  # type: ignore[no-untyped-def]
    run_id = start(s, a).json()["data"]["id"]
    runner.advance(engine, uuid.UUID(run_id))
    return run(s, run_id)


def test_research_agent_completes_read_only_run(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "research")
    out = _run(s, a, clean_db)
    assert out["status"] == "completed", out
    assert out["started_at"] and out["ended_at"]
    kinds = [x["kind"] for x in out["steps"]]
    assert kinds == [
        "started",
        "plan",
        "policy",
        "tool_result",
        "policy",
        "tool_result",
        "completed",
    ]
    policy = [x for x in out["steps"] if x["kind"] == "policy"]
    assert all(p["data"]["outcome"] == "ALLOW" for p in policy)
    assert out["steps"][3]["summary"].startswith("Read lead Aarav Mehta")
    with Session(clean_db) as db:
        decisions = db.scalars(
            select(PolicyDecision).where(PolicyDecision.run_id == uuid.UUID(out["id"]))
        ).all()
        assert sorted(d.tool_name for d in decisions) == ["knowledge.search", "lead.read"]
        assert {p["decision_id"] for p in policy} == {str(d.id) for d in decisions}
        execs = db.scalars(select(ToolExecution).order_by(ToolExecution.seq)).all()
        assert [(e.seq, e.tool_name, e.status) for e in execs] == [
            (0, "lead.read", "succeeded"),
            (1, "knowledge.search", "succeeded"),
        ]
    assert out["steps_used"] == 2 and out["cursor"] == 2


def test_advance_on_finished_run_does_nothing(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    out = _run(s, agent(s, "research"), clean_db)
    assert runner.advance(clean_db, uuid.UUID(out["id"])) == "completed"
    assert len(run(s, out["id"])["steps"]) == len(out["steps"])


def test_ungranted_tool_is_blocked(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "follow_up", preset="autonomous", grants=["lead.read"])
    out = _run(s, a, clean_db)
    assert out["status"] == "failed" and out["error_code"] == "POLICY_DENIED"
    blocked = [x for x in out["steps"] if x["kind"] == "blocked"]
    assert len(blocked) == 1 and blocked[0]["tool_name"] == "crm.note.create"
    assert "TOOL_NOT_GRANTED" in blocked[0]["data"]["reason_codes"]
    with Session(clean_db) as db:
        notes = db.scalar(
            select(func.count()).select_from(Activity).where(Activity.activity_type == "agent.note")
        )
        assert notes == 0
        assert (
            db.scalar(
                select(func.count())
                .select_from(ToolExecution)
                .where(ToolExecution.tool_name == "crm.note.create")
            )
            == 0
        )


def test_autonomous_follow_up_writes_note_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "follow_up", preset="autonomous")
    out = _run(s, a, clean_db)
    assert out["status"] == "completed", out
    with Session(clean_db) as db:
        notes = db.scalars(select(Activity).where(Activity.activity_type == "agent.note")).all()
        assert len(notes) == 1 and notes[0].actor_type == "agent"


def test_step_budget_stops_run(api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    real = planner.plan
    monkeypatch.setattr(planner, "plan", lambda *a, **k: [real(*a, **k)[0]] * 12)
    s = setup(api)
    out = _run(s, agent(s, "research"), clean_db)
    assert out["status"] == "failed" and out["error_code"] == "STEP_BUDGET_EXCEEDED"
    assert out["steps_used"] == out["step_budget"] == 8


def test_invalid_tool_input_fails_run(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(
        planner,
        "plan",
        lambda *a, **k: [
            planner.PlannedCall(tool_name="knowledge.search", input={"query": ""}, purpose="x")
        ],
    )
    s = setup(api)
    out = _run(s, agent(s, "research"), clean_db)
    assert out["status"] == "failed" and out["error_code"] == "INVALID_TOOL_INPUT"
    assert out["steps"][-1]["kind"] == "failed"
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(ToolExecution)) == 0
