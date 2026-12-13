"""P8-03 availability settings and the conflict check that prevents silent double booking.

``reserve`` serialises every booking/scheduling decision of one tenant with a transaction-level
advisory lock, then re-counts overlapping live sessions. The caller inserts its session in the
same transaction, so the lock is held until that insert commits.
"""

import uuid
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos.models import TERMINAL_SESSION, DemoSession
from app.modules.scheduling.models import DEFAULT_WEEK, AvailabilitySchedule
from app.modules.scheduling.slots import ScheduleSpec
from app.modules.tenants.models import Tenant

DEFAULTS: dict[str, Any] = {
    "holidays": [],
    "buffer_minutes": 10,
    "min_notice_minutes": 240,
    "booking_window_days": 30,
    "max_concurrent": 1,
}


def get_schedule(db: Session, tenant_id: uuid.UUID) -> AvailabilitySchedule | None:
    return db.scalar(
        select(AvailabilitySchedule).where(AvailabilitySchedule.tenant_id == tenant_id)
    )


def spec_for(db: Session, tenant_id: uuid.UUID) -> ScheduleSpec:
    row = get_schedule(db, tenant_id)
    if row is None:
        tz = db.scalar(select(Tenant.default_timezone).where(Tenant.id == tenant_id)) or "UTC"
        return ScheduleSpec(timezone=tz, weekly=DEFAULT_WEEK, **DEFAULTS)
    return ScheduleSpec(
        timezone=row.timezone,
        weekly=row.weekly_json,
        holidays=list(row.holidays or []),
        buffer_minutes=row.buffer_minutes,
        min_notice_minutes=row.min_notice_minutes,
        booking_window_days=row.booking_window_days,
        max_concurrent=row.max_concurrent,
    )


def schedule_out(db: Session, tenant_id: uuid.UUID) -> dict[str, Any]:
    spec = spec_for(db, tenant_id)
    return {
        "saved": get_schedule(db, tenant_id) is not None,
        "timezone": spec.timezone,
        "weekly": spec.weekly,
        "holidays": [d.isoformat() for d in spec.holidays],
        "buffer_minutes": spec.buffer_minutes,
        "min_notice_minutes": spec.min_notice_minutes,
        "booking_window_days": spec.booking_window_days,
        "max_concurrent": spec.max_concurrent,
    }


def save_schedule(
    db: Session,
    tenant_id: uuid.UUID,
    timezone: str,
    weekly: dict[str, list[list[str]]],
    holidays: list[date],
    buffer_minutes: int,
    min_notice_minutes: int,
    booking_window_days: int,
    max_concurrent: int,
) -> None:
    row = get_schedule(db, tenant_id)
    if row is None:
        row = AvailabilitySchedule(tenant_id=tenant_id, timezone=timezone, weekly_json={})
        db.add(row)
    row.timezone, row.weekly_json, row.holidays = timezone, weekly, holidays
    row.buffer_minutes, row.min_notice_minutes = buffer_minutes, min_notice_minutes
    row.booking_window_days, row.max_concurrent = booking_window_days, max_concurrent
    db.flush()


def busy(
    db: Session,
    tenant_id: uuid.UUID,
    start: datetime,
    end: datetime,
    ignore_session_id: uuid.UUID | None = None,
) -> list[tuple[datetime, datetime]]:
    q = select(DemoSession.start_at, DemoSession.end_at).where(
        DemoSession.tenant_id == tenant_id,
        DemoSession.status.not_in(TERMINAL_SESSION),
        DemoSession.start_at < end,
        DemoSession.end_at > start,
    )
    if ignore_session_id is not None:
        q = q.where(DemoSession.id != ignore_session_id)
    rows = db.execute(q).all()
    return [(r[0], r[1]) for r in rows]


def lock_tenant(db: Session, tenant_id: uuid.UUID) -> None:
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"slots:{tenant_id}"})


def reserve(
    db: Session,
    tenant_id: uuid.UUID,
    start: datetime,
    end: datetime,
    ignore_session_id: uuid.UUID | None = None,
) -> None:
    """Raise 409 SLOT_TAKEN unless one more session fits at [start, end). Holds the tenant lock
    until the caller's transaction ends."""
    lock_tenant(db, tenant_id)
    spec = spec_for(db, tenant_id)
    pad = timedelta(minutes=spec.buffer_minutes)
    q = select(func.count()).where(
        DemoSession.tenant_id == tenant_id,
        DemoSession.status.not_in(TERMINAL_SESSION),
        DemoSession.start_at < end + pad,
        DemoSession.end_at > start - pad,
    )
    if ignore_session_id is not None:
        q = q.where(DemoSession.id != ignore_session_id)
    if (db.scalar(q) or 0) >= spec.max_concurrent:
        raise AppError(
            "SLOT_TAKEN",
            "That time is no longer free. Please choose another time.",
            409,
        )
