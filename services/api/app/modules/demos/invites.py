"""P8-05 invite tokens: random bearer tokens shown once; only their sha256 is stored."""

import hashlib
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.modules.demos.models import DemoInvite, DemoSession


def iso(value: datetime | None) -> str | None:
    """Every time the API returns is UTC (storage is UTC; the DB session may not be)."""
    return value.astimezone(UTC).isoformat() if value is not None else None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def new_token() -> tuple[str, str]:
    raw = secrets.token_urlsafe(24)
    return raw, hash_token(raw)


def join_path(token: str) -> str:
    return f"/join/{token}"


def create_invite(
    db: Session,
    session: DemoSession,
    role: str,
    label: str,
    max_uses: int,
    expires_at: datetime,
) -> tuple[DemoInvite, str]:
    raw, digest = new_token()
    inv = DemoInvite(
        tenant_id=session.tenant_id,
        session_id=session.id,
        token_hash=digest,
        role=role,
        label=label,
        max_uses=max_uses,
        expires_at=expires_at,
    )
    db.add(inv)
    db.flush()
    return inv, raw


def state(inv: DemoInvite, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    if inv.revoked_at is not None:
        return "revoked"
    if inv.expires_at <= now:
        return "expired"
    if inv.use_count >= inv.max_uses:
        return "used_up"
    return "active"


def invite_out(inv: DemoInvite) -> dict[str, Any]:
    return {
        "id": str(inv.id),
        "role": inv.role,
        "label": inv.label,
        "expires_at": iso(inv.expires_at),
        "max_uses": inv.max_uses,
        "use_count": inv.use_count,
        "revoked_at": iso(inv.revoked_at),
        "state": state(inv),
    }


def revoke_all(db: Session, session: DemoSession, now: datetime | None = None) -> None:
    for inv in db.scalars(
        select(DemoInvite).where(
            DemoInvite.session_id == session.id, DemoInvite.revoked_at.is_(None)
        )
    ):
        inv.revoked_at = now or datetime.now(UTC)
    db.flush()


def revoke(db: Session, tenant_id: uuid.UUID, invite_id: uuid.UUID) -> DemoInvite:
    inv = db.scalar(
        select(DemoInvite)
        .where(DemoInvite.id == invite_id, DemoInvite.tenant_id == tenant_id)
        .with_for_update()
    )
    if inv is None:
        raise not_found()
    if inv.revoked_at is None:
        inv.revoked_at = datetime.now(UTC)
        session = db.get(DemoSession, inv.session_id)
        if session is not None:
            from app.modules.demos.lifecycle import event

            event(db, session, "invite.revoked", "staff", {"invite_id": str(inv.id)})
    db.flush()
    return inv


def unavailable() -> Exception:
    """The one answer for every unusable token: unknown, expired, revoked, used up, ended."""
    from app.core.errors import AppError

    return AppError(
        "INVITE_UNAVAILABLE",
        "This link is not valid any more. Ask the person who sent it for a new one.",
        404,
    )


def resolve(
    db: Session, token: str, lock: bool = False, need_uses: bool = False
) -> tuple[DemoInvite, DemoSession]:
    from app.modules.demos.models import TERMINAL_SESSION

    q = select(DemoInvite).where(DemoInvite.token_hash == hash_token(token))
    inv = db.scalar(q.with_for_update() if lock else q)
    if inv is None:
        raise unavailable()
    s = state(inv)
    if s in ("revoked", "expired") or (need_uses and s == "used_up"):
        raise unavailable()
    sq = select(DemoSession).where(
        DemoSession.id == inv.session_id, DemoSession.tenant_id == inv.tenant_id
    )
    session = db.scalar(sq.with_for_update() if lock else sq)
    if session is None or session.status in TERMINAL_SESSION:
        raise unavailable()
    return inv, session
