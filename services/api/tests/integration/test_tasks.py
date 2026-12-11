"""P6-01 durable task queue: dedupe, atomic claim, leases, bounded retries."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.orchestration import tasks
from app.modules.orchestration.models import Task
from tests.conftest import create_tenant, register

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _tenant(api) -> uuid.UUID:  # type: ignore[no-untyped-def]
    c = api()
    register(c, "t@x.test")
    return uuid.UUID(create_tenant(c)["id"])


def _enqueue(engine: Engine, tenant_id: uuid.UUID, ref: uuid.UUID | None = None) -> uuid.UUID:
    with Session(engine) as db, db.begin():
        t = tasks.enqueue(db, tenant_id, "test.kind", ref or uuid.uuid4(), run_after=NOW)
        return t.id


def _task(engine: Engine, task_id: uuid.UUID) -> Task:
    with Session(engine) as db:
        t = db.get(Task, task_id)
        assert t is not None
        db.expunge(t)
        return t


def test_enqueue_dedupes_queued(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid, ref = _tenant(api), uuid.uuid4()
    a = _enqueue(clean_db, tid, ref)
    b = _enqueue(clean_db, tid, ref)
    assert a == b
    with Session(clean_db) as db:
        assert len(db.scalars(select(Task)).all()) == 1


def test_claim_takes_each_task_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid = _tenant(api)
    task_id = _enqueue(clean_db, tid)
    first = tasks.claim(clean_db, NOW)
    second = tasks.claim(clean_db, NOW)
    assert [c.id for c in first.claimed] == [task_id]
    assert second.claimed == []
    t = _task(clean_db, task_id)
    assert t.status == "running" and t.attempts == 1
    assert t.lease_expires_at == NOW + tasks.LEASE


def test_not_due_task_is_not_claimed(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid = _tenant(api)
    _enqueue(clean_db, tid)
    assert tasks.claim(clean_db, NOW - timedelta(seconds=1)).claimed == []


def test_expired_lease_is_reclaimed(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid = _tenant(api)
    task_id = _enqueue(clean_db, tid)
    tasks.claim(clean_db, NOW)  # this worker "crashes"
    assert tasks.claim(clean_db, NOW + tasks.LEASE - timedelta(seconds=1)).claimed == []
    again = tasks.claim(clean_db, NOW + tasks.LEASE + timedelta(seconds=1))
    assert [c.id for c in again.claimed] == [task_id]
    assert _task(clean_db, task_id).attempts == 2


def test_retry_backs_off_then_fails_after_max_attempts(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid = _tenant(api)
    task_id = _enqueue(clean_db, tid)
    now = NOW
    outcomes = []
    for _ in range(tasks.MAX_ATTEMPTS):
        claimed = tasks.claim(clean_db, now + timedelta(hours=1)).claimed
        assert [c.id for c in claimed] == [task_id]
        now = now + timedelta(hours=1)
        outcomes.append(tasks.fail_or_retry(clean_db, task_id, "BOOM", now))
        t = _task(clean_db, task_id)
        if outcomes[-1] == "retry":
            delay = (t.run_after - now).total_seconds()
            assert 2**t.attempts <= delay <= 2**t.attempts + 1
    assert outcomes == ["retry", "retry", "failed"]
    t = _task(clean_db, task_id)
    assert t.status == "failed" and t.last_error == "BOOM" and t.finished_at is not None


def test_reclaim_after_max_attempts_gives_up(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid = _tenant(api)
    task_id = _enqueue(clean_db, tid)
    now = NOW
    for _ in range(tasks.MAX_ATTEMPTS):
        assert tasks.claim(clean_db, now).claimed  # claimed, then the worker dies every time
        now = now + tasks.LEASE + timedelta(seconds=1)
    result = tasks.claim(clean_db, now)
    assert result.claimed == []
    assert [g.id for g in result.gave_up] == [task_id]
    t = _task(clean_db, task_id)
    assert t.status == "failed" and t.last_error == "TOO_MANY_ATTEMPTS"


def test_complete_marks_done(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid = _tenant(api)
    task_id = _enqueue(clean_db, tid)
    tasks.claim(clean_db, NOW)
    tasks.complete(clean_db, task_id, NOW)
    t = _task(clean_db, task_id)
    assert t.status == "done" and t.finished_at == NOW
    # a finished task does not block a new one for the same ref
    with Session(clean_db) as db, db.begin():
        assert tasks.enqueue(db, tid, t.kind, t.ref_id).id != task_id


def test_cancel_for_only_touches_queued(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    tid, ref = _tenant(api), uuid.uuid4()
    running = _enqueue(clean_db, tid, ref)
    tasks.claim(clean_db, NOW)
    queued = _enqueue(clean_db, tid, ref)
    assert queued != running
    with Session(clean_db) as db, db.begin():
        tasks.cancel_for(db, tid, "test.kind", ref)
    assert _task(clean_db, queued).status == "cancelled"
    assert _task(clean_db, running).status == "running"
