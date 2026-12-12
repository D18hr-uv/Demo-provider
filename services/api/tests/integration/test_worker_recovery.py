"""P6-08 worker: restart recovery, retries, and side effects that happen exactly once."""

import threading
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import Message
from app.modules.orchestration import executors, runner, tasks, worker
from app.modules.orchestration.models import SimulatedMessage, Task
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _messages(engine: Engine) -> int:
    with Session(engine) as db:
        sim = len(db.scalars(select(SimulatedMessage)).all())
        return sim + len(db.scalars(select(Message).where(Message.direction == "out")).all())


def _tasks(engine: Engine) -> list[Task]:
    with Session(engine) as db:
        rows = list(db.scalars(select(Task).order_by(Task.created_at)).all())
        for r in rows:
            db.expunge(r)
        return rows


def test_restart_does_not_lose_accepted_task(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = start(s, agent(s, "research")).json()["data"]["id"]
    now = tasks.utcnow()
    claimed = tasks.claim(clean_db, now).claimed  # a worker takes it ... and dies
    assert len(claimed) == 1
    assert worker.run_pending(clean_db, now=now + timedelta(minutes=1)) == 0  # lease still held
    assert run(s, run_id)["status"] == "queued"
    assert worker.run_pending(clean_db, now=now + tasks.LEASE + timedelta(seconds=1)) == 1
    assert run(s, run_id)["status"] == "completed"
    assert [t.status for t in _tasks(clean_db)] == ["done"]


def test_crash_mid_side_effect_does_not_repeat_it(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = start(s, agent(s, "outreach", preset="autonomous")).json()["data"]["id"]
    real = executors.execute
    crashed = {"done": False}

    def crash_after_send(db, run_row, execution):  # type: ignore[no-untyped-def]
        out = real(db, run_row, execution)
        if execution.tool_name == "email.send" and not crashed["done"]:
            crashed["done"] = True
            raise RuntimeError("worker died after the provider call")
        return out

    monkeypatch.setattr(executors, "execute", crash_after_send)
    now = tasks.utcnow()
    worker.run_pending(clean_db, now=now)
    assert run(s, run_id)["status"] == "running"
    assert _tasks(clean_db)[0].status == "queued"  # scheduled for a retry
    worker.run_pending(clean_db, now=now + timedelta(minutes=1))
    assert run(s, run_id)["status"] == "completed"
    assert _messages(clean_db) == 1


def test_crash_after_commit_does_not_repeat_it(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = start(s, agent(s, "outreach", preset="autonomous")).json()["data"]["id"]
    real_complete = tasks.complete
    calls = {"n": 0}

    def die_before_marking_done(engine, task_id, now=None):  # type: ignore[no-untyped-def]
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("worker died before marking the task done")
        return real_complete(engine, task_id, now)

    monkeypatch.setattr(tasks, "complete", die_before_marking_done)
    now = tasks.utcnow()
    worker.run_pending(clean_db, now=now)
    assert run(s, run_id)["status"] == "completed"
    worker.run_pending(clean_db, now=now + timedelta(minutes=1))
    assert _messages(clean_db) == 1
    assert _tasks(clean_db)[0].status == "done"


def test_two_workers_do_not_double_execute(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = uuid.UUID(start(s, agent(s, "outreach", preset="autonomous")).json()["data"]["id"])
    barrier = threading.Barrier(2)
    errors: list[BaseException] = []

    def go() -> None:
        try:
            barrier.wait()
            runner.advance(clean_db, run_id)
        except BaseException as exc:  # pragma: no cover - surfaced below
            errors.append(exc)

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert run(s, str(run_id))["status"] == "completed"
    assert _messages(clean_db) == 1
    kinds = [x["kind"] for x in run(s, str(run_id))["steps"]]
    assert kinds.count("tool_result") == 3 and kinds.count("completed") == 1


def test_failing_step_retries_then_fails_run(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = start(s, agent(s, "research")).json()["data"]["id"]

    def broken(db, run_row, execution):  # type: ignore[no-untyped-def]
        raise RuntimeError("adapter down")

    monkeypatch.setattr(executors, "execute", broken)
    now = tasks.utcnow()
    for i in range(tasks.MAX_ATTEMPTS):
        assert worker.run_pending(clean_db, now=now + timedelta(minutes=i)) == 1
    out = run(s, run_id)
    assert out["status"] == "failed" and out["error_code"] == "WORKER_FAILED"
    assert out["steps"][-1]["kind"] == "failed"
    assert [t.status for t in _tasks(clean_db)] == ["failed"]
    assert worker.run_pending(clean_db, now=now + timedelta(hours=1)) == 0


def test_lease_exhaustion_fails_run(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    run_id = start(s, agent(s, "research")).json()["data"]["id"]
    now = tasks.utcnow()
    for _ in range(tasks.MAX_ATTEMPTS):
        assert tasks.claim(clean_db, now).claimed  # every worker dies holding it
        now += tasks.LEASE + timedelta(seconds=1)
    worker.run_pending(clean_db, now=now)
    out = run(s, run_id)
    assert out["status"] == "failed" and out["error_code"] == "WORKER_GAVE_UP"


def test_expiry_sweep_skips_action(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.modules.orchestration import approvals

    s = setup(api)
    run_id = start(s, agent(s, "outreach", preset="supervised")).json()["data"]["id"]
    worker.run_pending(clean_db)
    out = run(s, run_id)
    assert out["status"] == "waiting_approval"
    later = tasks.utcnow() + approvals.APPROVAL_TTL + timedelta(minutes=5)
    worker.run_pending(clean_db, now=later)
    out = run(s, run_id)
    assert out["status"] == "completed"
    assert [x["tool_name"] for x in out["steps"] if x["kind"] == "skipped"] == ["email.send"]
    assert _messages(clean_db) == 0


def test_api_kicks_the_worker_after_the_response(
    api, clean_db: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:  # type: ignore[no-untyped-def]
    from app.modules.orchestration import routes

    monkeypatch.undo()  # use the real kick: TestClient runs background tasks after the response
    assert routes.kick_worker is not None
    s = setup(api)
    run_id = start(s, agent(s, "research")).json()["data"]["id"]
    assert run(s, run_id)["status"] == "completed"
