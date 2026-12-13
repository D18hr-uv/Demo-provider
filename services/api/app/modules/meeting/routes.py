"""Staff meeting endpoints: capability manifest, observer/co-host room tokens."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict

from app.core.envelope import ok
from app.core.errors import AppError
from app.core.permissions import role_has
from app.modules.identity.dependencies import DbDep
from app.modules.meeting import adapter as adapter_mod
from app.modules.meeting import control, rooms
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["meeting"])
Reader = Annotated[TenantContext, Depends(require_permission("demo.read"))]
Scheduler = Annotated[TenantContext, Depends(require_permission("demo.schedule"))]


class RoomTokenIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["observer", "cohost"] = "observer"


@router.get("/meeting/capabilities")
def capabilities(ctx: Reader) -> dict[str, Any]:
    return ok(adapter_mod.get_adapter().capabilities().__dict__)


@router.post("/demo-sessions/{session_id}/room-token")
def room_token(session_id: uuid.UUID, body: RoomTokenIn, ctx: Reader, db: DbDep) -> dict[str, Any]:
    # Watching is read-only (demo.read); co-hosting can take over, so it needs demo.schedule.
    if body.role == "cohost" and not role_has(ctx.role, "demo.schedule"):
        raise AppError("FORBIDDEN", "You do not have permission for this action.", 403)
    return ok(rooms.staff_token(db, ctx.tenant_id, ctx.user_id, session_id, body.role))


@router.post("/demo-sessions/{session_id}/takeover")
def takeover(session_id: uuid.UUID, ctx: Scheduler, db: DbDep) -> dict[str, Any]:
    return ok(control.takeover(db, ctx.tenant_id, session_id, ctx.user_id))


@router.post("/demo-sessions/{session_id}/return-to-ai")
def return_to_ai(session_id: uuid.UUID, ctx: Scheduler, db: DbDep) -> dict[str, Any]:
    return ok(control.return_to_ai(db, ctx.tenant_id, session_id, ctx.user_id))


@router.post("/demo-sessions/{session_id}/end")
def end(session_id: uuid.UUID, ctx: Scheduler, db: DbDep) -> dict[str, Any]:
    return ok(control.end_session(db, ctx.tenant_id, session_id, ctx.user_id))


@router.get("/demo-sessions/{session_id}/shots/{shot_id}")
def session_shot(
    session_id: uuid.UUID, shot_id: uuid.UUID, ctx: Reader, db: DbDep, request: Request
) -> Response:
    shot = rooms.shot_for_staff(db, ctx.tenant_id, session_id, shot_id)
    return Response(
        content=request.app.state.object_store.get(shot.object_key),
        media_type="image/png",
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )
