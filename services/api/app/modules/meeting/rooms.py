"""P9-02/03 room access: short-lived, role-scoped room tokens for admitted guests and staff.

Guests prove admission with their participant token (only its hash is stored). Nothing here
exposes tenant, CRM or other guests' details."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos import invites, lifecycle, sessions
from app.modules.demos.invites import iso
from app.modules.demos.models import (
    DemoAsset,
    DemoConfig,
    DemoInvite,
    DemoParticipant,
    DemoSession,
    DemoShot,
)
from app.modules.identity.models import User
from app.modules.meeting import adapter as adapter_mod
from app.modules.meeting.adapter import TOKEN_TTL_SECONDS

OPEN = ("waiting", "live", "degraded")


def room_name(session: DemoSession) -> str:
    return f"demo-{session.id}"


def unavailable() -> AppError:
    return AppError(
        "PARTICIPANT_UNAVAILABLE", "This place in the demo is no longer valid. Join again.", 404
    )


def participant(db: Session, raw: str | None) -> tuple[DemoParticipant, DemoSession]:
    if not raw:
        raise unavailable()
    p = db.scalar(
        select(DemoParticipant).where(DemoParticipant.token_hash == invites.hash_token(raw))
    )
    session = db.get(DemoSession, p.session_id) if p else None
    if p is None or session is None or p.left_at is not None:
        raise unavailable()
    if session.status in ("completed", "cancelled", "no_show", "failed"):
        raise unavailable()
    invite = db.get(DemoInvite, p.invite_id) if p.invite_id else None
    if invite is not None and invite.revoked_at is not None:
        raise unavailable()
    return p, session


def _open_room(db: Session, session: DemoSession) -> str:
    if session.status not in OPEN:
        raise AppError("ROOM_NOT_OPEN", "The room is not open yet. Please wait in the lobby.", 409)
    adapter = adapter_mod.get_adapter()
    name = room_name(session)
    if not adapter.healthy():
        raise AppError(
            "ROOM_UNAVAILABLE",
            "The meeting room cannot be reached right now. The presentation is shown instead.",
            503,
        )
    adapter.ensure_room(name, session.capacity + 4)
    if session.room_ref != name or session.provider_mode != adapter.capabilities().mode:
        session.room_ref, session.provider_mode = name, adapter.capabilities().mode
    return name


def _out(
    db: Session, session: DemoSession, name: str, identity: str, role: str, label: str
) -> dict[str, Any]:
    adapter = adapter_mod.get_adapter()
    demo = db.get(DemoConfig, session.demo_config_id)
    assert demo is not None
    snap = sessions.published(db, demo, session.demo_version)
    token = adapter.token(name, identity, label, role)
    lifecycle.event(
        db, session, "room.token_issued", "system", {"role": role, "identity": identity}
    )
    return {
        "url": adapter.url,
        "token": token,
        "room": name,
        "identity": identity,
        "role": role,
        "expires_at": iso(datetime.now(UTC) + timedelta(seconds=TOKEN_TTL_SECONDS)),
        "provider_mode": adapter.capabilities().mode,
        "provider_label": adapter.capabilities().label,
        "host_state": session.host_state,
        "controller": session.controller,
        "status": session.status,
        "disclosure": snap["disclosure"],
        "demo_name": snap["name"],
        "start_at": iso(session.start_at),
        "end_at": iso(session.end_at),
        "steps": [
            {"kind": st["kind"], "title": st["title"], "config": st.get("config") or {}}
            for st in snap.get("steps", [])
        ],
    }


def guest_token(db: Session, raw: str | None) -> dict[str, Any]:
    p, session = participant(db, raw)
    db.refresh(session, with_for_update=True)
    name = _open_room(db, session)
    return _out(db, session, name, f"p-{p.id}", p.role, p.display_name)


def staff_token(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, session_id: uuid.UUID, role: str
) -> dict[str, Any]:
    session = sessions.get_session(db, tenant_id, session_id, lock=True)
    name = _open_room(db, session)
    user = db.get(User, user_id)
    label = (
        f"{user.display_name if user else 'Team'} ({'co-host' if role == 'cohost' else 'observer'})"
    )
    return _out(db, session, name, f"staff-{user_id}", role, label)


def asset_for_guest(db: Session, raw: str | None, asset_id: uuid.UUID) -> DemoAsset:
    """Only files in the session's published version, for an admitted participant."""
    _, session = participant(db, raw)
    demo = db.get(DemoConfig, session.demo_config_id)
    assert demo is not None
    snap = sessions.published(db, demo, session.demo_version)
    if str(asset_id) not in {str(a["id"]) for a in snap.get("assets", [])}:
        raise AppError("NOT_FOUND", "That file is not part of this demo.", 404)
    asset = db.scalar(
        select(DemoAsset).where(DemoAsset.id == asset_id, DemoAsset.tenant_id == session.tenant_id)
    )
    if asset is None:
        raise AppError("NOT_FOUND", "That file is not part of this demo.", 404)
    return asset


def _shot(db: Session, session: DemoSession, shot_id: uuid.UUID) -> DemoShot:
    shot = db.scalar(
        select(DemoShot).where(
            DemoShot.id == shot_id,
            DemoShot.session_id == session.id,
            DemoShot.tenant_id == session.tenant_id,
        )
    )
    if shot is None:
        raise AppError("NOT_FOUND", "That screenshot is not part of this session.", 404)
    return shot


def shot_for_guest(db: Session, raw: str | None, shot_id: uuid.UUID) -> DemoShot:
    """A screenshot from this participant's own session only."""
    _, session = participant(db, raw)
    return _shot(db, session, shot_id)


def shot_for_staff(
    db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID, shot_id: uuid.UUID
) -> DemoShot:
    return _shot(db, sessions.get_session(db, tenant_id, session_id), shot_id)


def guest_state(db: Session, raw: str | None) -> dict[str, Any]:
    """What a guest's room page polls: no names, no tenant data."""
    _, session = participant(db, raw)
    return {
        "status": session.status,
        "controller": session.controller,
        "host_state": session.host_state,
        "current_step": session.current_step,
        "end_at": iso(session.end_at),
    }


def presentation(db: Session, raw: str | None) -> dict[str, Any]:
    """The published steps, for the static fallback when the room or AI host cannot run."""
    _, session = participant(db, raw)
    demo = db.get(DemoConfig, session.demo_config_id)
    assert demo is not None
    snap = sessions.published(db, demo, session.demo_version)
    return {
        "demo_name": snap["name"],
        "disclosure": snap["disclosure"],
        "steps": [
            {"kind": st["kind"], "title": st["title"], "config": st.get("config") or {}}
            for st in snap.get("steps", [])
        ],
    }
