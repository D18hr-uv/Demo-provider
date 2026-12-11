import uuid
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import get_db
from app.modules.identity import service

SESSION_COOKIE = "aisw_session"


@dataclass(frozen=True)
class CurrentUser:
    id: uuid.UUID
    email: str
    display_name: str


def get_current_user(
    request: Request, db: Annotated[Session, Depends(get_db, scope="function")]
) -> CurrentUser:
    token = request.cookies.get(SESSION_COOKIE)
    user = service.user_for_token(db, token) if token else None
    if user is None:
        raise AppError("UNAUTHENTICATED", "Sign in required.", 401)
    return CurrentUser(id=user.id, email=user.email_norm, display_name=user.display_name)


CurrentUserDep = Annotated[CurrentUser, Depends(get_current_user)]
# scope="function": commit before the response is sent, so a failed commit is a 500,
# never a success the client was already told about.
DbDep = Annotated[Session, Depends(get_db, scope="function")]
