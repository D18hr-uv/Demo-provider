from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.scheduling import availability
from app.modules.scheduling.schemas import AvailabilityIn
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["scheduling"])
Reader = Annotated[TenantContext, Depends(require_permission("demo.read"))]
Manager = Annotated[TenantContext, Depends(require_permission("schedule.manage"))]


@router.get("/scheduling/availability")
def get_availability(ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(availability.schedule_out(db, ctx.tenant_id))


@router.put("/scheduling/availability")
def put_availability(body: AvailabilityIn, ctx: Manager, db: DbDep) -> dict[str, Any]:
    availability.save_schedule(db, ctx.tenant_id, **body.model_dump())
    return ok(availability.schedule_out(db, ctx.tenant_id))
