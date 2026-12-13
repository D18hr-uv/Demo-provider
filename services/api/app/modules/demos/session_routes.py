import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.core.envelope import ok
from app.modules.demos import invites, sessions
from app.modules.identity.dependencies import DbDep
from app.modules.orchestration import routes as orchestration_routes
from app.modules.scheduling.schemas import valid_timezone
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["demo-sessions"])
Reader = Annotated[TenantContext, Depends(require_permission("demo.read"))]
Scheduler = Annotated[TenantContext, Depends(require_permission("demo.schedule"))]
Manager = Annotated[TenantContext, Depends(require_permission("demo.manage"))]


class ScheduleIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start_at: AwareDatetime
    timezone: str
    capacity: int | None = Field(default=None, ge=1, le=50)
    max_uses: int | None = Field(default=None, ge=1, le=500)
    expires_at: AwareDatetime | None = None

    _tz = field_validator("timezone")(valid_timezone)


class CancelIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)] | None = None


class InviteIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["attendee", "observer", "cohost"] = "attendee"
    label: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] = ""
    max_uses: int = Field(default=1, ge=1, le=500)
    expires_at: AwareDatetime | None = None


def _created(inv_session: Any, raw: str) -> dict[str, Any]:
    return {"join_url": invites.join_path(raw), **inv_session}


@router.post("/demos/{demo_id}/sessions", status_code=201)
def schedule_session(
    demo_id: uuid.UUID, body: ScheduleIn, ctx: Scheduler, db: DbDep
) -> dict[str, Any]:
    session, raw = sessions.schedule_shared(
        db,
        ctx.tenant_id,
        ctx.user_id,
        demo_id,
        body.start_at,
        body.timezone,
        body.capacity,
        body.max_uses,
        body.expires_at,
    )
    return ok(_created({"session": sessions.session_out(db, session, detail=True)}, raw))


@router.get("/demos/{demo_id}/booking-link")
def get_booking_link(demo_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(sessions.booking_link_out(sessions.booking_link(db, ctx.tenant_id, demo_id)))


@router.post("/demos/{demo_id}/booking-link", status_code=201)
def create_booking_link(demo_id: uuid.UUID, ctx: Manager, db: DbDep) -> dict[str, Any]:
    return ok(sessions.booking_link_out(sessions.create_booking_link(db, ctx.tenant_id, demo_id)))


@router.delete("/demos/{demo_id}/booking-link", status_code=204)
def delete_booking_link(demo_id: uuid.UUID, ctx: Manager, db: DbDep) -> Response:
    sessions.revoke_booking_link(db, ctx.tenant_id, demo_id)
    return Response(status_code=204)


@router.get("/demo-sessions")
def list_sessions(
    ctx: Reader, db: DbDep, demo_id: uuid.UUID | None = None, status: str | None = None
) -> dict[str, Any]:
    rows = sessions.list_sessions(db, ctx.tenant_id, demo_id, status)
    return ok([sessions.session_out(db, s) for s in rows])


@router.get("/demo-sessions/{session_id}")
def get_session(session_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    session = sessions.get_session(db, ctx.tenant_id, session_id)
    return ok(sessions.session_out(db, session, detail=True))


@router.post("/demo-sessions/{session_id}/cancel")
def cancel_session(
    session_id: uuid.UUID,
    body: CancelIn,
    ctx: Scheduler,
    db: DbDep,
    request: Request,
    background: BackgroundTasks,
) -> dict[str, Any]:
    session = sessions.cancel_session(db, ctx.tenant_id, session_id, "staff", body.reason)
    orchestration_routes.kick_worker(request, background)
    return ok(sessions.session_out(db, session, detail=True))


@router.post("/demo-sessions/{session_id}/invites", status_code=201)
def add_invite(session_id: uuid.UUID, body: InviteIn, ctx: Scheduler, db: DbDep) -> dict[str, Any]:
    inv, raw = sessions.add_invite(
        db, ctx.tenant_id, session_id, body.role, body.label, body.max_uses, body.expires_at
    )
    return ok(_created({"invite": invites.invite_out(inv)}, raw))


@router.post("/demo-invites/{invite_id}/revoke")
def revoke_invite(invite_id: uuid.UUID, ctx: Scheduler, db: DbDep) -> dict[str, Any]:
    return ok(invites.invite_out(invites.revoke(db, ctx.tenant_id, invite_id)))


@router.get("/demo-sessions/{session_id}/events")
def session_events(session_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(sessions.events(db, ctx.tenant_id, session_id))
