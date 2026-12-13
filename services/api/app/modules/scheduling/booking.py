"""P8-06 public booking through a booking link. Each booking is its own demo session with a
personal invite. The page exposes only free slots and the demo description."""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.crm import service as crm
from app.modules.crm.models import Contact, Lead
from app.modules.demos import emails, invites, lifecycle, service
from app.modules.demos.invites import iso
from app.modules.demos.models import BookingLink, DemoConfig, DemoSession
from app.modules.demos.sessions import local_label, new_session
from app.modules.scheduling import availability
from app.modules.scheduling.models import Booking
from app.modules.scheduling.slots import free_slots

PAGE_DAYS = 14
BOOKINGS_PER_HOUR = 10


def privacy_notice(business: str) -> str:
    return (
        f"{business} uses your name and email only to run this demo and send you the link and "
        "a reminder. The session is not recorded or transcribed."
    )


def resolve_link(db: Session, key: str) -> tuple[BookingLink, DemoConfig]:
    link = db.scalar(
        select(BookingLink).where(BookingLink.link_key == key, BookingLink.revoked_at.is_(None))
    )
    demo = db.get(DemoConfig, link.demo_config_id) if link else None
    if link is None or demo is None or demo.current_version is None or demo.status == "archived":
        raise AppError("NOT_FOUND", "This booking page does not exist.", 404)
    return link, demo


def offered(
    db: Session,
    demo: DemoConfig,
    now: datetime,
    days: int | None = None,
    ignore_session_id: uuid.UUID | None = None,
    include_busy: bool = True,
) -> list[datetime]:
    spec = availability.spec_for(db, demo.tenant_id)
    horizon = now + timedelta(days=spec.booking_window_days + 1)
    busy = (
        availability.busy(db, demo.tenant_id, now - timedelta(days=1), horizon, ignore_session_id)
        if include_busy
        else []
    )
    return free_slots(spec, demo.duration_minutes, busy, now, days)


def page(db: Session, key: str, tz: str | None, now: datetime | None = None) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    link, demo = resolve_link(db, key)
    spec = availability.spec_for(db, demo.tenant_id)
    zone = tz or spec.timezone
    business = service.business_name(db, demo)
    return {
        "business_name": business,
        "demo": {
            "name": demo.name,
            "description": demo.description,
            "objective": demo.objective,
            "duration_minutes": demo.duration_minutes,
        },
        "disclosure": service.disclosure(db, demo),
        "privacy_notice": privacy_notice(business),
        "recording": bool((demo.policies_json or {}).get("recording", False)),
        "timezone": zone,
        "slots": [
            {"start_at": s.isoformat(), "label": local_label(s, zone)}
            for s in offered(db, demo, now, PAGE_DAYS)
        ],
    }


def _request_hash(body: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def check_offered(
    db: Session,
    demo: DemoConfig,
    start: datetime,
    now: datetime,
    ignore_session_id: uuid.UUID | None = None,
) -> None:
    if start in set(offered(db, demo, now, ignore_session_id=ignore_session_id)):
        return
    if start in set(offered(db, demo, now, include_busy=False)):
        raise AppError("SLOT_TAKEN", "That time was just taken. Please choose another time.", 409)
    raise AppError(
        "SLOT_NOT_OFFERED", "That time is not available. Please pick one of the times shown.", 422
    )


def _contact(db: Session, tenant_id: uuid.UUID, email: str) -> Contact | None:
    return db.scalar(
        select(Contact).where(Contact.tenant_id == tenant_id, Contact.email_norm == email.lower())
    )


def booking_out(db: Session, booking: Booking, session: DemoSession, raw: str) -> dict[str, Any]:
    return {
        "booking_id": str(booking.id),
        "join_url": invites.join_path(raw),
        "session": {
            "start_at": iso(session.start_at),
            "end_at": iso(session.end_at),
            "timezone": booking.attendee_timezone,
            "start_local": local_label(session.start_at, booking.attendee_timezone),
            "status": session.status,
        },
    }


def _personal_invite(db: Session, session: DemoSession) -> str:
    _, raw = invites.create_invite(
        db, session, "attendee", "Booking link", 5, session.end_at + timedelta(minutes=60)
    )
    return raw


def book(
    db: Session,
    key: str,
    idem_key: str,
    start: datetime,
    name: str,
    email: str,
    tz: str,
    now: datetime | None = None,
) -> tuple[dict[str, Any], bool]:
    """Returns (result, created). Replaying the same request returns the same booking."""
    now = now or datetime.now(UTC)
    link, demo = resolve_link(db, key)
    digest = _request_hash(
        {"start_at": start.astimezone(UTC), "name": name, "email": email.lower(), "tz": tz}
    )
    availability.lock_tenant(db, demo.tenant_id)
    existing = db.scalar(
        select(Booking).where(
            Booking.tenant_id == demo.tenant_id, Booking.idempotency_key == idem_key
        )
    )
    if existing is not None:
        if existing.request_hash != digest:
            raise AppError(
                "IDEMPOTENCY_MISMATCH",
                "This request key was already used for a different booking.",
                409,
            )
        session = db.get(DemoSession, existing.session_id)
        assert session is not None
        return booking_out(db, existing, session, _personal_invite(db, session)), False
    recent = db.scalar(
        select(func.count()).where(
            Booking.booking_link_id == link.id, Booking.created_at > now - timedelta(hours=1)
        )
    )
    if (recent or 0) >= BOOKINGS_PER_HOUR:
        raise AppError("RATE_LIMITED", "Too many bookings right now. Please try later.", 429)
    start = start.astimezone(UTC)
    check_offered(db, demo, start, now)
    session = new_session(db, demo, "booking", start, tz, 1, None, now)
    contact = _contact(db, demo.tenant_id, email)
    booking = Booking(
        tenant_id=demo.tenant_id,
        session_id=session.id,
        booking_link_id=link.id,
        contact_id=contact.id if contact else None,
        attendee_name=name,
        attendee_email=email.lower(),
        attendee_timezone=tz,
        idempotency_key=idem_key,
        request_hash=digest,
    )
    db.add(booking)
    db.flush()
    if contact is not None:
        lead_id = db.scalar(select(Lead.id).where(Lead.contact_id == contact.id))
        if lead_id is not None:
            crm.record_activity(
                db,
                demo.tenant_id,
                "lead",
                lead_id,
                "demo.booked",
                None,
                f'Booked the demo "{demo.name}" for {local_label(start, tz)}',
                ref_id=session.id,
                actor_type="contact",
            )
    emails.queue(db, session, "confirm")
    return booking_out(db, booking, session, _personal_invite(db, session)), True


def _booking_session(db: Session, token: str) -> tuple[Booking, DemoSession, DemoConfig]:
    _, session = invites.resolve(db, token, lock=True)
    booking = db.scalar(select(Booking).where(Booking.session_id == session.id))
    demo = db.get(DemoConfig, session.demo_config_id)
    if booking is None or demo is None or booking.status != "confirmed":
        raise invites.unavailable()
    if session.status != "scheduled":
        raise AppError("TOO_LATE", "This demo is about to start and can no longer be changed.", 409)
    return booking, session, demo


def reschedule(
    db: Session, token: str, start: datetime, now: datetime | None = None
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    booking, session, demo = _booking_session(db, token)
    start = start.astimezone(UTC)
    check_offered(db, demo, start, now, session.id)
    availability.reserve(
        db, session.tenant_id, start, start + timedelta(minutes=demo.duration_minutes), session.id
    )
    old = session.start_at
    session.start_at, session.end_at = start, start + timedelta(minutes=demo.duration_minutes)
    session.reminder_sent_at = None
    lifecycle.event(db, session, "session.rescheduled", "visitor", {"from": iso(old)})
    emails.queue(db, session, "rescheduled")
    db.flush()
    return {
        "session": {
            "start_at": iso(session.start_at),
            "timezone": booking.attendee_timezone,
            "start_local": local_label(session.start_at, booking.attendee_timezone),
            "status": session.status,
        }
    }


def cancel(db: Session, token: str) -> dict[str, Any]:
    booking, session, _ = _booking_session(db, token)
    lifecycle.transition(db, session, "cancelled", "visitor", "Cancelled by the attendee")
    booking.status = "cancelled"
    emails.queue(db, session, "cancelled")
    invites.revoke_all(db, session)
    return {"status": session.status}


def valid_zone(tz: str | None) -> str | None:
    if not tz:
        return None
    try:
        ZoneInfo(tz)
    except Exception:
        return None
    return tz
