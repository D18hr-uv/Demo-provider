"""P6-02 agent runs: started in one transaction with their task; append-only step events."""

import uuid

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.modules.orchestration.models import AgentRun, Task
from tests.conftest import add_member, register
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    """These tests look at the queued state, so the after-response worker kick is disabled."""
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def test_start_run_queues_task_in_same_transaction(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "research")
    r = start(s, a)
    assert r.status_code == 202, r.text
    out = r.json()["data"]
    assert out["status"] == "queued"
    assert out["agent_id"] == a["id"] and out["lead_id"] == s["lead"]["id"]
    assert out["agent_version"] == a["current_version"]
    assert out["prompt_version"] == a["prompt_version"]
    assert out["model_version"] == "deterministic-runner/1"
    assert out["steps"] == [] and out["pending_approval"] is None
    with Session(clean_db) as db:
        task = db.scalar(select(Task).where(Task.ref_id == uuid.UUID(out["id"])))
        assert task is not None and task.kind == "agent_run.advance" and task.status == "queued"
    assert run(s, out["id"])["id"] == out["id"]
    listed = s["c"].get(f"/api/v1/agents/{a['id']}/runs", headers=s["h"]).json()["data"]
    assert [x["id"] for x in listed] == [out["id"]]
    by_lead = (
        s["c"]
        .get("/api/v1/agent-runs", headers=s["h"], params={"lead_id": s["lead"]["id"]})
        .json()["data"]
    )
    assert [x["id"] for x in by_lead] == [out["id"]]


def test_start_run_requires_active_agent(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "research", status="draft")
    r = start(s, a)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "AGENT_NOT_ACTIVE"


def test_start_run_unknown_lead_is_404(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "research")
    assert start(s, a, str(uuid.uuid4())).status_code == 404


def test_run_is_tenant_scoped(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "research")
    run_id = start(s, a).json()["data"]["id"]
    other = setup(api, "other@x.test")
    assert other["c"].get(f"/api/v1/agent-runs/{run_id}", headers=other["h"]).status_code == 404
    assert start(other, a).status_code == 404  # someone else's agent
    assert start(s, a, other["lead"]["id"]).status_code == 404  # someone else's lead


def test_viewer_roles_cannot_start_runs(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a = agent(s, "research")
    analyst = api()
    u = register(analyst, "analyst@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "analyst")
    r = analyst.post(
        f"/api/v1/agents/{a['id']}/runs", headers=s["h"], json={"lead_id": s["lead"]["id"]}
    )
    assert r.status_code == 403
    # but every role can read runs
    run_id = start(s, a).json()["data"]["id"]
    assert analyst.get(f"/api/v1/agent-runs/{run_id}", headers=s["h"]).status_code == 200


def test_steps_are_append_only(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.modules.orchestration import service

    s = setup(api)
    a = agent(s, "research")
    run_id = uuid.UUID(start(s, a).json()["data"]["id"])
    with Session(clean_db) as db, db.begin():
        r = db.get(AgentRun, run_id)
        assert r is not None
        service.add_step(db, r, "started", "Run started")
        service.add_step(db, r, "plan", "Planned 2 steps")
    steps = run(s, str(run_id))["steps"]
    assert [(x["seq"], x["kind"]) for x in steps] == [(1, "started"), (2, "plan")]
    with pytest.raises(DBAPIError), clean_db.begin() as conn:
        conn.execute(text("UPDATE agent_run_steps SET summary = 'edited'"))
