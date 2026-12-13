"""P8-06 public join and lobby (DEMO-006/007). A guest joins through a scoped invite without a
tenant account; the join is refused with one generic answer whenever the token is unusable.
Joining consumes one invite use atomically; returning with one's participant token does not."""

from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos import invites, lifecycle, service
from app.modules.demos.invites import iso
from app.modules.demos.models import DemoConfig, DemoInvite, DemoParticipant, DemoSession
from app.modules.demos.schemas import Access
from app.modules.demos.sessions import ROOM_NOTE, local_label, published, slot_out
from app.modules.scheduling.models import Booking

STATUS_TEXT = {
    "scheduled": "The lobby opens {lobby} before the start.",
    "preparing": "Getting the session ready.",
    "waiting": "You are in the lobby. The session starts at the scheduled time.",
    "live": "The session is live.",
    "degraded": "The session is having trouble. Please stay on this page.",
    "completed": "The session has ended. Thank you for joining.",
    "cancelled": "This session was cancelled.",
    "no_show": "This session ended because nobody joined.",
    "failed": "This session could not run. The team will follow up.",
}


def _privacy(business: str) -> str:
    return (
        f"{business} uses the name you enter (and your email, if asked) only to run this "
        "session and follow up about it. The session is not recorded or transcribed."
    )


def _window(session: DemoSession) -> tuple[datetime, datetime]:
    return (
        session.start_at - timedelta(minutes=session.lobby_minutes),
        session.start_at + timedelta(minutes=session.late_join_minutes),
    )


def _demo(db: Session, session: DemoSession) -> DemoConfig:
    demo = db.get(DemoConfig, session.demo_config_id)
    assert demo is not None
    return demo


def details(db: Session, token: str) -> dict[str, Any]:
    inv, session = invites.resolve(db, token, need_uses=True)
    demo = _demo(db, session)
    snap = published(db, demo, session.demo_version)
    business = str(snap.get("business_name") or service.business_name(db, demo))
    opens, closes = _window(session)
    policies = snap.get("policies") or {}
    manage = session.mode == "booking" and inv.role == "attendee"
    return {
        "business_name": business,
        "demo": {
            "name": snap["name"],
            "description": snap.get("description") or "",
            "duration_minutes": snap["duration_minutes"],
        },
        "start_at": iso(session.start_at),
        "end_at": iso(session.end_at),
        "timezone": session.timezone,
        "start_local": local_label(session.start_at, session.timezone),
        "status": session.status,
        "disclosure": snap["disclosure"],
        "recording": bool(policies.get("recording", False)),
        "transcription": bool(policies.get("transcription", False)),
        "privacy_notice": _privacy(business),
        "role": inv.role,
        "registration": Access(**snap["access"]).registration,
        "lobby_opens_at": iso(opens),
        "late_join_until": iso(closes),
        "room_mode": session.provider_mode,
        "can_manage_booking": manage,
        "reschedule_slots": _reschedule_slots(db, session, demo) if manage else [],
    }


def _reschedule_slots(db: Session, session: DemoSession, demo: DemoConfig) -> list[dict[str, str]]:
    """For a booked session still ahead: the free times it could move to (in the guest's zone)."""
    from app.modules.scheduling import booking as booking_service

    if session.mode != "booking" or session.status != "scheduled":
        return []
    b = db.scalar(select(Booking).where(Booking.session_id == session.id))
    zone = b.attendee_timezone if b else session.timezone
    minutes = int((session.end_at - session.start_at).total_seconds() // 60)
    times = booking_service.offered(
        db,
        demo,
        datetime.now(UTC),
        booking_service.PAGE_DAYS,
        ignore_session_id=session.id,
        duration=minutes,
    )
    return [slot_out(t, zone) for t in times]


def _participant(db: Session, participant_token: str | None) -> DemoParticipant | None:
    if not participant_token:
        return None
    return db.scalar(
        select(DemoParticipant).where(
            DemoParticipant.token_hash == invites.hash_token(participant_token)
        )
    )


def lobby_state(db: Session, p: DemoParticipant, session: DemoSession) -> dict[str, Any]:
    waiting = db.scalar(
        select(func.count()).where(
            DemoParticipant.session_id == session.id, DemoParticipant.left_at.is_(None)
        )
    )
    return {
        "status": session.status,
        "message": STATUS_TEXT[session.status].format(lobby=f"{session.lobby_minutes} minutes"),
        "start_at": iso(session.start_at),
        "start_local": local_label(session.start_at, session.timezone),
        "room_mode": session.provider_mode,
        "room_note": ROOM_NOTE if session.provider_mode == "PLANNED" else None,
        "in_lobby": waiting or 0,
        "you": {"display_name": p.display_name, "role": p.role, "left": p.left_at is not None},
    }


def join(
    db: Session,
    token: str,
    display_name: str,
    email: str | None,
    participant_token: str | None,
    now: datetime | None = None,
) -> tuple[dict[str, Any], bool]:
    """Returns (result, created)."""
    now = now or datetime.now(UTC)
    inv, session = invites.resolve(db, token, lock=True)
    existing = _participant(db, participant_token)
    if existing is not None and existing.session_id == session.id:
        if existing.left_at is not None:
            _check_window(session, now)
            existing.left_at = None
            lifecycle.event(
                db, session, "participant.rejoined", "guest", {"participant_id": str(existing.id)}
            )
        return {
            "participant_token": participant_token,
            "lobby": lobby_state(db, existing, session),
        }, False
    if invites.state(inv, now) != "active":
        raise invites.unavailable()
    demo = _demo(db, session)
    snap = published(db, demo, session.demo_version)
    if Access(**snap["access"]).registration == "name_email" and not email:
        raise AppError("EMAIL_REQUIRED", "This session asks for your email to join.", 422)
    _check_window(session, now)
    if inv.role == "attendee":
        present = db.scalar(
            select(func.count()).where(
                DemoParticipant.session_id == session.id,
                DemoParticipant.role == "attendee",
                DemoParticipant.left_at.is_(None),
            )
        )
        if (present or 0) >= session.capacity:
            raise AppError("SESSION_FULL", "This session is full.", 409)
    used = db.scalar(
        update(DemoInvite)
        .where(
            DemoInvite.id == inv.id,
            DemoInvite.use_count < DemoInvite.max_uses,
            DemoInvite.revoked_at.is_(None),
            DemoInvite.expires_at > now,
        )
        .values(use_count=DemoInvite.use_count + 1)
        .returning(DemoInvite.id)
    )
    if used is None:
        raise invites.unavailable()
    raw, digest = invites.new_token()
    booking = db.scalar(select(Booking).where(Booking.session_id == session.id))
    p = DemoParticipant(
        tenant_id=session.tenant_id,
        session_id=session.id,
        invite_id=inv.id,
        token_hash=digest,
        display_name=display_name,
        email=email.lower() if email else None,
        contact_id=booking.contact_id if booking else None,
        role=inv.role,
    )
    db.add(p)
    db.flush()
    lifecycle.event(
        db, session, "participant.joined", "guest", {"participant_id": str(p.id), "role": p.role}
    )
    return {"participant_token": raw, "lobby": lobby_state(db, p, session)}, True


def _check_window(session: DemoSession, now: datetime) -> None:
    opens, closes = _window(session)
    if now < opens:
        raise AppError(
            "LOBBY_NOT_OPEN",
            f"The lobby opens {session.lobby_minutes} minutes before the start.",
            409,
            details=[{"opens_at": iso(opens)}],
        )
    if now > closes:
        raise AppError("LATE_JOIN_CLOSED", "It is too late to join this session.", 409)


def lobby(db: Session, participant_token: str | None) -> dict[str, Any]:
    p = _participant(db, participant_token)
    session = db.get(DemoSession, p.session_id) if p else None
    if p is None or session is None:
        raise invites.unavailable()
    return lobby_state(db, p, session)


def leave(db: Session, token: str, participant_token: str | None) -> dict[str, Any]:
    _, session = invites.resolve(db, token, lock=True)
    p = _participant(db, participant_token)
    if p is None or p.session_id != session.id:
        raise invites.unavailable()
    if p.left_at is None:
        p.left_at = datetime.now(UTC)
        lifecycle.event(db, session, "participant.left", "guest", {"participant_id": str(p.id)})
    db.flush()
    return lobby_state(db, p, session)
