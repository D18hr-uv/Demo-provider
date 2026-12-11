import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.modules.identity.models import User, UserSession


def get_user_by_email(db: Session, email_norm: str) -> User | None:
    return db.scalar(select(User).where(User.email_norm == email_norm))


def add_user(db: Session, user: User) -> User:
    db.add(user)
    db.flush()
    return user


def add_session(db: Session, user_id: uuid.UUID, token_hash: str, expires_at: datetime) -> None:
    db.add(UserSession(user_id=user_id, token_hash=token_hash, expires_at=expires_at))
    db.flush()


def get_active_session_user(db: Session, token_hash: str, now: datetime) -> User | None:
    return db.scalar(
        select(User)
        .join(UserSession, UserSession.user_id == User.id)
        .where(
            UserSession.token_hash == token_hash,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            User.status == "active",
        )
    )


def revoke_session(db: Session, token_hash: str, now: datetime) -> None:
    db.execute(
        update(UserSession)
        .where(UserSession.token_hash == token_hash, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
