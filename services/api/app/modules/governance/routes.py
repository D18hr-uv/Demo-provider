import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.core.envelope import ok
from app.modules.governance import service
from app.modules.governance.schemas import EvaluateIn
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(prefix="/governance", tags=["governance"])


@router.post("/evaluate")
def evaluate(
    body: EvaluateIn,
    ctx: Annotated[TenantContext, Depends(require_permission("governance.evaluate"))],
    db: DbDep,
) -> dict[str, Any]:
    return ok(service.evaluate_action(db, ctx.tenant_id, ctx.user_id, body).model_dump(mode="json"))


@router.get("/decisions")
def decisions(
    ctx: Annotated[TenantContext, Depends(require_permission("governance.read"))],
    db: DbDep,
    agent_id: Annotated[uuid.UUID | None, Query()] = None,
) -> dict[str, Any]:
    rows = service.list_decisions(db, ctx.tenant_id, agent_id)
    return ok([r.model_dump(mode="json") for r in rows])
