"""P6-01 durable task queue on Postgres (worker contract, compendium §6).

Claims are atomic (``FOR UPDATE SKIP LOCKED``) and leased: a worker that dies leaves its task
``running`` until the lease expires, then another worker reclaims it. Retries are bounded and
back off exponentially with jitter.
"""

import random
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import Engine, and_, or_, select, update
from sqlalchemy.orm import Session

from app.modules.orchestration.models import Task

LEASE = timedelta(minutes=5)
MAX_ATTEMPTS = 3


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class ClaimedTask:
    id: uuid.UUID
    tenant_id: uuid.UUID
    kind: str
    ref_id: uuid.UUID
    attempts: int


@dataclass
class ClaimResult:
    claimed: list[ClaimedTask] = field(default_factory=list)
    gave_up: list[ClaimedTask] = field(default_factory=list)


def _view(t: Task) -> ClaimedTask:
    return ClaimedTask(t.id, t.tenant_id, t.kind, t.ref_id, t.attempts)


def enqueue(
    db: Session,
    tenant_id: uuid.UUID,
    kind: str,
    ref_id: uuid.UUID,
    run_after: datetime | None = None,
) -> Task:
    """Queue work in the caller's transaction; returns the already-queued task if there is one."""
    existing = db.scalar(
        select(Task).where(
            Task.tenant_id == tenant_id,
            Task.kind == kind,
            Task.ref_id == ref_id,
            Task.status == "queued",
        )
    )
    if existing is not None:
        return existing
    task = Task(
        tenant_id=tenant_id,
        kind=kind,
        ref_id=ref_id,
        status="queued",
        max_attempts=MAX_ATTEMPTS,
        run_after=run_after or utcnow(),
    )
    db.add(task)
    db.flush()
    return task


def claim(engine: Engine, now: datetime | None = None, limit: int = 10) -> ClaimResult:
    now = now or utcnow()
    result = ClaimResult()
    with Session(engine) as db, db.begin():
        due = or_(
            and_(Task.status == "queued", Task.run_after <= now),
            and_(Task.status == "running", Task.lease_expires_at < now),
        )
        rows = db.scalars(
            select(Task)
            .where(due)
            .order_by(Task.run_after, Task.id)
            .limit(limit)
            .with_for_update(skip_locked=True)
        ).all()
        for t in rows:
            if t.status == "running" and t.attempts >= t.max_attempts:
                t.status, t.last_error, t.finished_at = "failed", "TOO_MANY_ATTEMPTS", now
                t.lease_expires_at = None
                result.gave_up.append(_view(t))
                continue
            t.status = "running"
            t.attempts += 1
            t.lease_expires_at = now + LEASE
            result.claimed.append(_view(t))
    return result


def complete(engine: Engine, task_id: uuid.UUID, now: datetime | None = None) -> None:
    with Session(engine) as db, db.begin():
        db.execute(
            update(Task)
            .where(Task.id == task_id, Task.status == "running")
            .values(status="done", finished_at=now or utcnow(), lease_expires_at=None)
        )


def backoff(attempts: int) -> timedelta:
    return timedelta(seconds=2**attempts + random.uniform(0, 1))  # noqa: S311 (jitter, not crypto)


def fail_or_retry(
    engine: Engine, task_id: uuid.UUID, error: str, now: datetime | None = None
) -> Literal["retry", "failed"]:
    now = now or utcnow()
    with Session(engine) as db, db.begin():
        t = db.get(Task, task_id, with_for_update=True)
        if t is None or t.status != "running":
            return "failed"
        t.last_error = error[:500]
        t.lease_expires_at = None
        if t.attempts >= t.max_attempts:
            t.status, t.finished_at = "failed", now
            return "failed"
        t.status, t.run_after = "queued", now + backoff(t.attempts)
        return "retry"


def cancel_for(db: Session, tenant_id: uuid.UUID, kind: str, ref_id: uuid.UUID) -> None:
    db.execute(
        update(Task)
        .where(
            Task.tenant_id == tenant_id,
            Task.kind == kind,
            Task.ref_id == ref_id,
            Task.status == "queued",
        )
        .values(status="cancelled", finished_at=utcnow())
    )
