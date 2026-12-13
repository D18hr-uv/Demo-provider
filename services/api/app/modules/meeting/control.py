"""P9-06 human control of a demo room (spec "Human control", J-06).

Who controls the room lives in the database. The AI host checks ``ai_may_act`` under the session
row lock right before every message or step, so a committed takeover pauses the AI atomically.
Return to AI is an explicit action and is refused while the tenant emergency stop is on."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos import invites, lifecycle, sessions
from app.modules.demos.invites import iso
from app.modules.demos.models import DemoSession
from app.modules.meeting import adapter as adapter_mod
from app.modules.meeting.rooms import OPEN, room_name
from app.modules.orchestration import controls


def state(session: DemoSession) -> dict[str, Any]:
    return {
        "id": str(session.id),
        "status": session.status,
        "controller": session.controller,
        "host_state": session.host_state,
        "current_step": session.current_step,
        "ended_at": iso(session.ended_at),
    }


def ai_may_act(db: Session, session_id: uuid.UUID, lock: bool = False) -> bool:
    session = db.get(DemoSession, session_id, with_for_update=lock)
    if session is None or session.status not in OPEN or session.controller != "ai":
        return False
    return not controls.is_stopped(db, session.tenant_id)


def _open(db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID) -> DemoSession:
    session = sessions.get_session(db, tenant_id, session_id, lock=True)
    if session.status not in OPEN:
        raise AppError("ROOM_NOT_OPEN", "This session's room is not open.", 409)
    return session


def takeover(
    db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, Any]:
    session = _open(db, tenant_id, session_id)
    if session.controller == "human":
        raise AppError("ALREADY_HUMAN", "A person is already presenting this demo.", 409)
    session.controller, session.controller_user_id = "human", user_id
    lifecycle.event(db, session, "control.taken_over", "staff", {"user_id": str(user_id)})
    db.flush()
    return state(session)


def return_to_ai(
    db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, Any]:
    session = _open(db, tenant_id, session_id)
    if session.controller == "ai":
        raise AppError("ALREADY_AI", "The AI host is already presenting.", 409)
    if controls.is_stopped(db, tenant_id):
        raise AppError(
            "EMERGENCY_STOP", "The emergency stop is on. Turn it off before handing back.", 409
        )
    session.controller, session.controller_user_id = "ai", None
    lifecycle.event(db, session, "control.returned", "staff", {"user_id": str(user_id)})
    db.flush()
    return state(session)


def end_session(
    db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, Any]:
    session = sessions.get_session(db, tenant_id, session_id, lock=True)
    if session.status == "live":
        lifecycle.transition(db, session, "completed", "staff", "Ended by the team")
    elif session.status == "degraded":
        lifecycle.transition(db, session, "failed", "staff", "HOST_FAILED")
    elif session.status in ("scheduled", "preparing", "waiting"):
        session = sessions.cancel_session(db, tenant_id, session_id, "staff", "Ended by the team")
    else:
        raise AppError("ALREADY_ENDED", "This session has already ended.", 409)
    session.host_state = "ended"
    session.ended_at = session.ended_at or datetime.now(UTC)
    invites.revoke_all(db, session)
    adapter_mod.get_adapter().close_room(room_name(session))
    db.flush()
    return state(session)
