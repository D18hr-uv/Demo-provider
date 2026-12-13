"""P8-07 session scheduler (worker pass). Every move is a conditional claim, so two workers
ticking at once act once. A late worker catches a session up through each state in order."""

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from app.modules.crm import service as crm
from app.modules.crm.models import Lead
from app.modules.demos import emails, invites, lifecycle
from app.modules.demos.models import DemoConfig, DemoParticipant, DemoSession
from app.modules.scheduling.models import Booking

log = logging.getLogger("aisw.scheduler")

PREPARE_LEAD = timedelta(minutes=5)
END_GRACE = timedelta(minutes=1)  # the AI host normally ends its own session at end time
REMINDER_BEFORE = timedelta(hours=24)
REMINDER_CUTOFF = timedelta(hours=1)


@dataclass
class TickResult:
    moved: dict[str, int] = field(default_factory=dict)
    reminders: int = 0

    def bump(self, key: str) -> None:
        self.moved[key] = self.moved.get(key, 0) + 1


def _due(engine: Engine, status: str, before: str, now: datetime) -> list[uuid.UUID]:
    with Session(engine) as db:
        rows = db.execute(
            select(
                DemoSession.id,
                DemoSession.start_at,
                DemoSession.end_at,
                DemoSession.lobby_minutes,
                DemoSession.late_join_minutes,
            ).where(DemoSession.status == status, DemoSession.start_at <= now + timedelta(hours=2))
        ).all()
    due: list[uuid.UUID] = []
    for sid, start, end, lobby, late in rows:
        at = {
            "prepare": start - timedelta(minutes=lobby) - PREPARE_LEAD,
            "open": start - timedelta(minutes=lobby),
            "late": start + timedelta(minutes=late),
            "end": end,
            "overdue": end + END_GRACE,
        }[before]
        if at <= now:
            due.append(sid)
    return due


def _attendees(db: Session, session_id: uuid.UUID) -> int:
    return (
        db.scalar(
            select(func.count()).where(
                DemoParticipant.session_id == session_id, DemoParticipant.role == "attendee"
            )
        )
        or 0
    )


def _no_show_activity(db: Session, session: DemoSession) -> None:
    booking = db.scalar(select(Booking).where(Booking.session_id == session.id))
    if booking is None or booking.contact_id is None:
        return
    lead_id = db.scalar(select(Lead.id).where(Lead.contact_id == booking.contact_id))
    demo = db.get(DemoConfig, session.demo_config_id)
    if lead_id is None or demo is None:
        return
    crm.record_activity(
        db,
        session.tenant_id,
        "lead",
        lead_id,
        "demo.no_show",
        None,
        f'Did not join the demo "{demo.name}". Suggested next step: offer a new time.',
        ref_id=session.id,
        details={"suggestion": "rebook"},
        actor_type="system",
    )


def _claim(
    engine: Engine, sid: uuid.UUID, frm: str, to: str, reason: str | None, now: datetime
) -> DemoSession | None:
    with Session(engine) as db, db.begin():
        session = lifecycle.claim(db, sid, frm, to, reason, now)
        if session is not None and to == "no_show":
            _no_show_activity(db, session)
        return session


def _reminders(engine: Engine, now: datetime) -> int:
    with Session(engine) as db:
        due = db.scalars(
            select(DemoSession.id)
            .join(Booking, Booking.session_id == DemoSession.id)
            .where(
                DemoSession.status == "scheduled",
                DemoSession.reminder_sent_at.is_(None),
                DemoSession.start_at <= now + REMINDER_BEFORE,
                DemoSession.start_at > now + REMINDER_CUTOFF,
                Booking.created_at < DemoSession.start_at - REMINDER_BEFORE,
                Booking.status == "confirmed",
            )
        ).all()
    sent = 0
    for sid in due:
        with Session(engine) as db, db.begin():
            won = db.scalar(
                update(DemoSession)
                .where(DemoSession.id == sid, DemoSession.reminder_sent_at.is_(None))
                .values(reminder_sent_at=now)
                .returning(DemoSession.id)
            )
            if won is None:
                continue
            session = db.get(DemoSession, sid, populate_existing=True)
            assert session is not None
            if emails.queue(db, session, "reminder") is not None:
                sent += 1
    return sent


def _end_overdue(engine: Engine, sid: uuid.UUID, frm: str, now: datetime) -> bool:
    """A live or degraded session whose host is gone still has to end: a live one ran and is
    completed; a degraded one never claims completion (spec meeting-failure runbook)."""
    from app.modules.meeting import adapter as adapter_mod

    to, reason = ("completed", "SCHEDULED_END") if frm == "live" else ("failed", "HOST_FAILED")
    with Session(engine) as db, db.begin():
        session = lifecycle.claim(db, sid, frm, to, reason, now)
        if session is None:
            return False
        session.host_state = "ended"
        invites.revoke_all(db, session)
        name = session.room_ref or f"demo-{session.id}"
    try:
        adapter_mod.get_adapter().close_room(name)
    except Exception:  # noqa: BLE001 — an unreachable room server expires the room itself
        log.warning("could not close room %s", name)
    return True


def tick(engine: Engine, now: datetime | None = None) -> TickResult:
    now = now or datetime.now(UTC)
    out = TickResult()
    out.reminders = _reminders(engine, now)
    for sid in _due(engine, "scheduled", "prepare", now):
        if _claim(engine, sid, "scheduled", "preparing", None, now):
            out.bump("preparing")
    for sid in _due(engine, "preparing", "open", now):
        if _claim(engine, sid, "preparing", "waiting", None, now):
            out.bump("waiting")
    for sid in _due(engine, "waiting", "late", now):
        with Session(engine) as db:
            nobody = _attendees(db, sid) == 0
        if nobody and _claim(engine, sid, "waiting", "no_show", "NOBODY_JOINED", now):
            out.bump("no_show")
    for sid in _due(engine, "waiting", "end", now):
        if _claim(engine, sid, "waiting", "failed", "HOST_NOT_AVAILABLE", now):
            out.bump("failed")
    for frm in ("live", "degraded"):
        for sid in _due(engine, frm, "overdue", now):
            if _end_overdue(engine, sid, frm, now):
                out.bump("completed" if frm == "live" else "failed")
    return out
