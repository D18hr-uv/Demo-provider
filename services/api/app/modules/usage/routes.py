"""GET /usage/events — the tenant's usage ledger (spec API "Usage ledger")."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission
from app.modules.usage import service

router = APIRouter(tags=["usage"])
Reader = Annotated[TenantContext, Depends(require_permission("usage.read"))]


@router.get("/usage/events")
def usage_events(
    ctx: Reader,
    db: DbDep,
    feature: Annotated[str | None, Query(max_length=60)] = None,
    source_ref: Annotated[str | None, Query(max_length=100)] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
) -> dict[str, Any]:
    rows = service.events(db, ctx.tenant_id, feature, source_ref, limit)
    return ok([service.out(e) for e in rows])
