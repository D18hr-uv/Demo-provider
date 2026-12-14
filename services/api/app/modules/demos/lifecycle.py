"""P8-07 demo session state machine (spec: SCHEDULED -> PREPARING -> WAITING -> LIVE ->
COMPLETED; terminal CANCELLED, NO_SHOW, FAILED; DEGRADED recovers to LIVE or ends FAILED).

Every change goes through ``transition`` (row already locked by the caller) or ``claim``
(conditional UPDATE for workers), and every change appends a DemoEvent.
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos.models import TERMINAL_SESSION, DemoEvent, DemoSession

ALLOWED: dict[str, frozenset[str]] = {
    "scheduled": frozenset({"preparing", "cancelled"}),
    "preparing": frozenset({"waiting", "cancelled", "failed"}),
    "waiting": frozenset({"live", "cancelled", "no_show", "failed"}),
    "live": frozenset({"completed", "degraded", "failed"}),
    "degraded": frozenset({"live", "failed"}),
}


def can_transition(frm: str, to: str) -> bool:
    return to in ALLOWED.get(frm, frozenset())


def event(
    db: Session,
    session: DemoSession,
    event_type: str,
    actor: str = "system",
    data: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> None:
    db.add(
        DemoEvent(
            tenant_id=session.tenant_id,
            session_id=session.id,
            event_type=event_type,
            actor_ref=actor,
            data_redacted=data or {},
            occurred_at=now or datetime.now(UTC),
        )
    )


def _stamp(session: DemoSession, to: str, now: datetime, reason: str | None) -> None:
    if to == "live" and session.started_at is None:
        session.started_at = now
    if to in TERMINAL_SESSION:
        session.ended_at, session.end_reason = now, reason


def transition(
    db: Session,
    session: DemoSession,
    to: str,
    actor: str = "system",
    reason: str | None = None,
    now: datetime | None = None,
) -> None:
    if not can_transition(session.status, to):
        raise AppError(
            "ILLEGAL_TRANSITION",
            f"A {session.status.replace('_', ' ')} session cannot become {to.replace('_', ' ')}.",
            409,
        )
    now = now or datetime.now(UTC)
    frm = session.status
    session.status = to
    _stamp(session, to, now, reason)
    event(db, session, f"session.{to}", actor, {"from": frm, "reason": reason}, now)
    db.flush()
    _meter(db, session, to)


def _meter(db: Session, session: DemoSession, to: str) -> None:
    if to in TERMINAL_SESSION:
        from app.modules.demos.metering import meter_session  # usage imports demos models

        meter_session(db, session)


def claim(
    db: Session,
    session_id: uuid.UUID,
    frm: str,
    to: str,
    reason: str | None = None,
    now: datetime | None = None,
) -> DemoSession | None:
    """Move a session from ``frm`` to ``to`` only if it is still in ``frm``. Exactly one caller
    wins; the others get None. Used by the scheduler so two workers never both act."""
    assert can_transition(frm, to)
    now = now or datetime.now(UTC)
    values: dict[str, Any] = {"status": to}
    if to in TERMINAL_SESSION:
        values.update(ended_at=now, end_reason=reason)
    if to == "live":  # as transition() does: the first time it goes live is when it started
        values["started_at"] = func.coalesce(DemoSession.started_at, now)
    won = db.scalar(
        update(DemoSession)
        .where(DemoSession.id == session_id, DemoSession.status == frm)
        .values(**values)
        .returning(DemoSession.id)
    )
    if won is None:
        return None
    session = db.get(DemoSession, won, populate_existing=True)
    assert session is not None
    event(db, session, f"session.{to}", "scheduler", {"from": frm, "reason": reason}, now)
    db.flush()
    _meter(db, session, to)
    return session
