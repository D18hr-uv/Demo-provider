"""Analytics API (spec "Billing and analytics": sales-funnel, demos; plus dashboard overview)."""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.core.envelope import ok
from app.core.errors import AppError
from app.modules.analytics import metrics
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission
from app.modules.usage.service import month_start, next_month

router = APIRouter(tags=["analytics"])
Reader = Annotated[TenantContext, Depends(require_permission("analytics.read"))]
From = Annotated[datetime | None, Query(alias="from")]
To = Annotated[datetime | None, Query(alias="to")]


def _period(start: datetime | None, end: datetime | None, now: datetime) -> metrics.Period:
    s = (start or month_start(now)).astimezone(UTC)
    e = (end or next_month(now)).astimezone(UTC)
    if s >= e:
        raise AppError("BAD_PERIOD", "The period must start before it ends.", 422)
    return metrics.Period(s, e)


@router.get("/analytics/sales-funnel")
def sales_funnel(ctx: Reader, db: DbDep, start: From = None, end: To = None) -> dict[str, Any]:
    now = datetime.now(UTC)
    p = _period(start, end, now)
    return ok({"period": p.out(), "metrics": metrics.sales_funnel(db, ctx.tenant_id, p, now)})


@router.get("/analytics/demos")
def demo_metrics(ctx: Reader, db: DbDep, start: From = None, end: To = None) -> dict[str, Any]:
    now = datetime.now(UTC)
    p = _period(start, end, now)
    return ok({"period": p.out(), "metrics": metrics.demos(db, ctx.tenant_id, p, now)})


@router.get("/analytics/overview")
def overview(ctx: Reader, db: DbDep, start: From = None, end: To = None) -> dict[str, Any]:
    now = datetime.now(UTC)
    return ok(metrics.overview(db, ctx.tenant_id, _period(start, end, now), now))
