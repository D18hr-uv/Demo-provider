"""Usage ledger, period summary and rate card (spec API "Usage ledger", "Usage summary")."""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.core.envelope import ok
from app.core.errors import AppError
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


@router.get("/usage/summary")
def usage_summary(
    ctx: Reader,
    db: DbDep,
    start: Annotated[datetime | None, Query(alias="from")] = None,
    end: Annotated[datetime | None, Query(alias="to")] = None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    start = (start or service.month_start(now)).astimezone(UTC)
    end = (end or service.next_month(now)).astimezone(UTC)
    if start >= end:
        raise AppError("BAD_PERIOD", "The period must start before it ends.", 422)
    return ok(service.summary(db, ctx.tenant_id, start, end))


@router.get("/usage/rate-card")
def usage_rate_card(ctx: Reader) -> dict[str, Any]:
    return ok(service.rate_card())
