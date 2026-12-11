"""Identity use cases. PROTOTYPE-ONLY authentication; production uses OIDC/MFA (FR-IAM-001)."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.identity import repository
from app.modules.identity.models import User
from app.modules.identity.passwords import (
    hash_password,
    hash_token,
    new_session_token,
    verify_password,
)

SESSION_TTL = timedelta(days=7)


def invalid_credentials() -> AppError:
    return AppError("INVALID_CREDENTIALS", "Email or password is incorrect.", 401)


@dataclass(frozen=True)
class SignedIn:
    user: User
    token: str


def normalise_email(email: str) -> str:
    return email.strip().lower()


def _start_session(db: Session, user: User) -> SignedIn:
    token = new_session_token()
    repository.add_session(db, user.id, hash_token(token), datetime.now(UTC) + SESSION_TTL)
    return SignedIn(user=user, token=token)


def register(db: Session, email: str, password: str, display_name: str) -> SignedIn:
    email_norm = normalise_email(email)
    if repository.get_user_by_email(db, email_norm) is not None:
        raise AppError("EMAIL_TAKEN", "An account with this email already exists.", 409)
    try:
        with db.begin_nested():
            user = repository.add_user(
                db,
                User(
                    email_norm=email_norm,
                    display_name=display_name,
                    password_hash=hash_password(password),
                ),
            )
    except IntegrityError as exc:  # lost a race with a concurrent registration
        raise AppError("EMAIL_TAKEN", "An account with this email already exists.", 409) from exc
    return _start_session(db, user)


def login(db: Session, email: str, password: str) -> SignedIn:
    user = repository.get_user_by_email(db, normalise_email(email))
    ok = verify_password(user.password_hash if user else None, password)
    if not ok or user is None or user.status != "active":
        raise invalid_credentials()
    return _start_session(db, user)


def user_for_token(db: Session, token: str) -> User | None:
    return repository.get_active_session_user(db, hash_token(token), datetime.now(UTC))


def logout(db: Session, token: str | None) -> None:
    if token:
        repository.revoke_session(db, hash_token(token), datetime.now(UTC))
