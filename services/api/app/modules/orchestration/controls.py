"""Run controls and the tenant emergency stop (P6-06, FR-GOV-006, spec line 497).

The emergency stop pauses every unfinished run in the tenant and refuses new runs and resumes.
The policy evaluator denies every side-effecting tool while it is on (KILL_SWITCH); read-only
access keeps working. Lifting it restarts nothing by itself: a person resumes each run.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.orchestration import tasks
from app.modules.orchestration.models import TERMINAL, AgentRun, EmergencyStop

RUN_TASK = "agent_run.advance"
MIN_REASON = 5


def _latest(db: Session, tenant_id: uuid.UUID) -> EmergencyStop | None:
    return db.scalar(
        select(EmergencyStop)
        .where(EmergencyStop.tenant_id == tenant_id)
        .order_by(EmergencyStop.created_at.desc(), EmergencyStop.id.desc())
    )


def is_stopped(db: Session, tenant_id: uuid.UUID) -> bool:
    latest = _latest(db, tenant_id)
    return bool(latest and latest.active)


def require_not_stopped(db: Session, tenant_id: uuid.UUID) -> None:
    if is_stopped(db, tenant_id):
        raise AppError(
            "EMERGENCY_STOP_ACTIVE",
            "The emergency stop is on. Turn it off before running agents.",
            409,
        )


def stop_state(db: Session, tenant_id: uuid.UUID, paused_runs: int | None = None) -> dict[str, Any]:
    rows = db.scalars(
        select(EmergencyStop)
        .where(EmergencyStop.tenant_id == tenant_id)
        .order_by(EmergencyStop.created_at.desc(), EmergencyStop.id.desc())
        .limit(20)
    ).all()
    latest = rows[0] if rows else None
    out: dict[str, Any] = {
        "active": bool(latest and latest.active),
        "reason": latest.reason if latest else None,
        "changed_by": str(latest.actor_id) if latest and latest.actor_id else None,
        "changed_at": latest.created_at.isoformat() if latest else None,
        "history": [
            {
                "active": r.active,
                "reason": r.reason,
                "actor_id": str(r.actor_id) if r.actor_id else None,
                "at": r.created_at.isoformat(),
            }
            for r in rows
        ],
    }
    if paused_runs is not None:
        out["paused_runs"] = paused_runs
    return out


def pause(db: Session, run: AgentRun, reason: str, summary: str) -> None:
    from app.modules.orchestration.service import add_step

    run.status, run.pause_reason = "paused", reason
    tasks.cancel_for(db, run.tenant_id, RUN_TASK, run.id)
    add_step(db, run, "paused", summary, data={"reason": reason})


def set_stop(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, active: bool, reason: str
) -> dict[str, Any]:
    reason = " ".join(reason.split())
    if len(reason) < MIN_REASON:
        raise AppError(
            "REASON_REQUIRED", f"Give a reason of at least {MIN_REASON} characters.", 422
        )
    db.add(EmergencyStop(tenant_id=tenant_id, active=active, reason=reason, actor_id=user_id))
    db.flush()
    paused = 0
    if active:
        runs = db.scalars(
            select(AgentRun)
            .where(
                AgentRun.tenant_id == tenant_id,
                AgentRun.status.not_in((*TERMINAL, "paused")),
            )
            .order_by(AgentRun.id)
            .with_for_update()
        ).all()
        for run in runs:
            pause(db, run, "emergency_stop", f"Paused by the emergency stop: {reason}")
            paused += 1
    return stop_state(db, tenant_id, paused)


def _locked_run(db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun:
    from app.modules.orchestration.service import require_run

    run = require_run(db, tenant_id, run_id, for_update=True)
    if run.status in TERMINAL:
        raise AppError("RUN_FINISHED", f"This run is already {run.status}.", 409)
    return run


def pause_run(db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun:
    run = _locked_run(db, tenant_id, run_id)
    if run.status != "paused":
        pause(db, run, "manual", "Paused by a person.")
    return run


def resume_run(db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun:
    from app.modules.orchestration.service import add_step

    run = _locked_run(db, tenant_id, run_id)
    if run.status != "paused":
        raise AppError("RUN_NOT_PAUSED", "This run is not paused.", 409)
    require_not_stopped(db, tenant_id)
    run.status, run.pause_reason = "queued", None
    add_step(db, run, "resumed", "Resumed by a person.")
    tasks.enqueue(db, tenant_id, RUN_TASK, run.id)
    return run


def cancel_run(db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID) -> AgentRun:
    from app.modules.orchestration import approvals
    from app.modules.orchestration.service import add_step

    run = _locked_run(db, tenant_id, run_id)
    approvals.cancel_pending(db, run)
    tasks.cancel_for(db, tenant_id, RUN_TASK, run.id)
    run.status, run.ended_at, run.error_code = "cancelled", tasks.utcnow(), None
    add_step(db, run, "cancelled", "Cancelled by a person.")
    return run
