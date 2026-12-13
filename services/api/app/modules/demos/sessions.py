"""P8-04 scheduling shared sessions, booking links, cancel; staff views of sessions."""

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.demos import invites, lifecycle, service
from app.modules.demos.invites import iso
from app.modules.demos.models import (
    BookingLink,
    DemoConfig,
    DemoEvent,
    DemoInvite,
    DemoParticipant,
    DemoSession,
    DemoVersion,
)
from app.modules.demos.schemas import Access
from app.modules.scheduling import availability
from app.modules.scheduling.models import Booking

ROOM_NOTE = (
    "The meeting room opens with the lobby. You will check your camera and microphone first."
)


def require_published(db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID) -> DemoConfig:
    demo = service.get_demo(db, tenant_id, demo_id)
    if demo.current_version is None:
        raise AppError("DEMO_NOT_PUBLISHED", "Publish the demo before sharing it.", 422)
    return demo


def new_session(
    db: Session,
    demo: DemoConfig,
    mode: str,
    start: datetime,
    tz: str,
    capacity: int,
    user_id: uuid.UUID | None,
    now: datetime | None = None,
) -> DemoSession:
    now = now or datetime.now(UTC)
    if start < now + timedelta(minutes=5):
        raise AppError("START_IN_PAST", "Choose a start time at least 5 minutes from now.", 422)
    snap = published(db, demo)
    end = start + timedelta(minutes=int(snap["duration_minutes"]))
    availability.reserve(db, demo.tenant_id, start, end)
    access = Access(**snap["access"])
    assert demo.current_version is not None
    session = DemoSession(
        tenant_id=demo.tenant_id,
        demo_config_id=demo.id,
        demo_version=demo.current_version,
        mode=mode,
        start_at=start,
        end_at=end,
        timezone=tz,
        capacity=capacity,
        lobby_minutes=access.lobby_minutes,
        late_join_minutes=access.late_join_minutes,
        created_by=user_id,
    )
    db.add(session)
    db.flush()
    lifecycle.event(
        db, session, "session.scheduled", "staff" if user_id else "visitor", {"mode": mode}
    )
    return session


def schedule_shared(
    db: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    demo_id: uuid.UUID,
    start: datetime,
    tz: str,
    capacity: int | None,
    max_uses: int | None,
    expires_at: datetime | None,
) -> tuple[DemoSession, str]:
    demo = require_published(db, tenant_id, demo_id)
    cap = capacity or Access(**published(db, demo)["access"]).capacity
    session = new_session(db, demo, "shared", start, tz, cap, user_id)
    expiry = expires_at or session.end_at
    if expiry <= datetime.now(UTC):
        raise AppError("EXPIRY_IN_PAST", "The link must expire in the future.", 422)
    _, raw = invites.create_invite(
        db, session, "attendee", "Shared session link", max_uses or cap * 2, expiry
    )
    return session, raw


def get_session(
    db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID, lock: bool = False
) -> DemoSession:
    q = select(DemoSession).where(DemoSession.id == session_id, DemoSession.tenant_id == tenant_id)
    session = db.scalar(q.with_for_update() if lock else q)
    if session is None:
        raise not_found()
    return session


def cancel_session(
    db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID, actor: str, reason: str | None
) -> DemoSession:
    session = get_session(db, tenant_id, session_id, lock=True)
    lifecycle.transition(db, session, "cancelled", actor, reason or "Cancelled by the team")
    invites.revoke_all(db, session)
    booking = db.scalar(select(Booking).where(Booking.session_id == session.id))
    if booking is not None:
        booking.status = "cancelled"
        from app.modules.demos import emails

        emails.queue(db, session, "cancelled")
    db.flush()
    return session


def add_invite(
    db: Session,
    tenant_id: uuid.UUID,
    session_id: uuid.UUID,
    role: str,
    label: str,
    max_uses: int,
    expires_at: datetime | None,
) -> tuple[DemoInvite, str]:
    session = get_session(db, tenant_id, session_id, lock=True)
    if session.status in ("completed", "cancelled", "no_show", "failed"):
        raise AppError("SESSION_ENDED", "This session has ended.", 409)
    inv, raw = invites.create_invite(
        db, session, role, label, max_uses, expires_at or session.end_at
    )
    lifecycle.event(db, session, "invite.created", "staff", {"role": role})
    return inv, raw


def booking_link(db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID) -> BookingLink | None:
    return db.scalar(
        select(BookingLink)
        .where(
            BookingLink.tenant_id == tenant_id,
            BookingLink.demo_config_id == demo_id,
            BookingLink.revoked_at.is_(None),
        )
        .order_by(BookingLink.created_at.desc())
    )


def revoke_booking_link(db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID) -> None:
    service.get_demo(db, tenant_id, demo_id, lock=True)
    now = datetime.now(UTC)
    for link in db.scalars(
        select(BookingLink).where(
            BookingLink.tenant_id == tenant_id,
            BookingLink.demo_config_id == demo_id,
            BookingLink.revoked_at.is_(None),
        )
    ):
        link.revoked_at = now
    db.flush()


def create_booking_link(db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID) -> BookingLink:
    require_published(db, tenant_id, demo_id)
    revoke_booking_link(db, tenant_id, demo_id)
    link = BookingLink(
        tenant_id=tenant_id, demo_config_id=demo_id, link_key=secrets.token_urlsafe(12)
    )
    db.add(link)
    db.flush()
    return link


def booking_link_out(link: BookingLink | None) -> dict[str, Any] | None:
    if link is None:
        return None
    return {
        "id": str(link.id),
        "url": f"/book/{link.link_key}",
        "active": link.revoked_at is None,
        "created_at": iso(link.created_at),
    }


def published(db: Session, demo: DemoConfig, version: int | None = None) -> dict[str, Any]:
    """The immutable snapshot guests see: the given version, else the current one. Drafts never
    reach public pages or new sessions."""
    v = version or demo.current_version
    snap = db.scalar(
        select(DemoVersion.snapshot_json).where(
            DemoVersion.demo_config_id == demo.id, DemoVersion.version == v
        )
    )
    if snap is None:
        raise AppError("DEMO_NOT_PUBLISHED", "Publish this demo before scheduling it.", 422)
    return dict(snap)


def slot_out(at: datetime, tz: str) -> dict[str, str]:
    local = at.astimezone(ZoneInfo(tz))
    return {
        "start_at": iso(at) or "",
        "label": local_label(at, tz),
        "day_label": local.strftime("%a %d %b"),
        "time_label": local.strftime("%H:%M ") + (local.tzname() or tz),
    }


def local_label(at: datetime, tz: str) -> str:
    local = at.astimezone(ZoneInfo(tz))
    return local.strftime("%a %d %b %Y, %H:%M ") + (local.tzname() or tz)


def session_out(db: Session, session: DemoSession, detail: bool = False) -> dict[str, Any]:
    demo = db.get(DemoConfig, session.demo_config_id)
    out: dict[str, Any] = {
        "id": str(session.id),
        "demo_id": str(session.demo_config_id),
        "demo_name": demo.name if demo else "",
        "demo_version": session.demo_version,
        "mode": session.mode,
        "status": session.status,
        "start_at": iso(session.start_at),
        "end_at": iso(session.end_at),
        "timezone": session.timezone,
        "start_local": local_label(session.start_at, session.timezone),
        "capacity": session.capacity,
        "lobby_minutes": session.lobby_minutes,
        "late_join_minutes": session.late_join_minutes,
        "provider_mode": session.provider_mode,
        "controller": session.controller,
        "host_state": session.host_state,
        "current_step": session.current_step,
        "room_note": ROOM_NOTE if session.provider_mode == "PLANNED" else None,
        "end_reason": session.end_reason,
    }
    booking = db.scalar(select(Booking).where(Booking.session_id == session.id))
    out["booking"] = (
        {
            "attendee_name": booking.attendee_name,
            "attendee_email": booking.attendee_email,
            "attendee_timezone": booking.attendee_timezone,
            "status": booking.status,
            "contact_id": str(booking.contact_id) if booking.contact_id else None,
        }
        if booking
        else None
    )
    if detail:
        out["invites"] = [
            invites.invite_out(i)
            for i in db.scalars(
                select(DemoInvite)
                .where(DemoInvite.session_id == session.id)
                .order_by(DemoInvite.created_at)
            )
        ]
        out["participants"] = [
            {
                "id": str(p.id),
                "display_name": p.display_name,
                "email": p.email,
                "role": p.role,
                "joined_at": iso(p.joined_at),
                "left_at": iso(p.left_at),
            }
            for p in db.scalars(
                select(DemoParticipant)
                .where(DemoParticipant.session_id == session.id)
                .order_by(DemoParticipant.joined_at)
            )
        ]
    return out


def list_sessions(
    db: Session, tenant_id: uuid.UUID, demo_id: uuid.UUID | None, status: str | None
) -> list[DemoSession]:
    q = select(DemoSession).where(DemoSession.tenant_id == tenant_id)
    if demo_id is not None:
        q = q.where(DemoSession.demo_config_id == demo_id)
    if status is not None:
        q = q.where(DemoSession.status == status)
    return list(db.scalars(q.order_by(DemoSession.start_at.desc()).limit(200)))


def events(db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID) -> list[dict[str, Any]]:
    session = get_session(db, tenant_id, session_id)
    return [
        {
            "event_type": e.event_type,
            "occurred_at": iso(e.occurred_at),
            "actor": e.actor_ref,
            "data": e.data_redacted,
        }
        for e in db.scalars(
            select(DemoEvent).where(DemoEvent.session_id == session.id).order_by(DemoEvent.seq)
        )
    ]
