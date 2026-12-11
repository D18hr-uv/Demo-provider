import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.research import service
from app.modules.research.schemas import ItemReview
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["research"])
Reader = Annotated[TenantContext, Depends(require_permission("lead.read"))]
Researcher = Annotated[TenantContext, Depends(require_permission("lead.research"))]


@router.post("/leads/{lead_id}/research", status_code=201)
def run_research(lead_id: uuid.UUID, ctx: Researcher, db: DbDep) -> dict[str, Any]:
    return ok(service.run_research(db, ctx, lead_id).model_dump(mode="json"))


@router.get("/leads/{lead_id}/research")
def get_research(lead_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.get_research(db, ctx.tenant_id, lead_id).model_dump(mode="json"))


@router.patch("/leads/{lead_id}/research/items/{item_id}")
def review_item(
    lead_id: uuid.UUID, item_id: uuid.UUID, body: ItemReview, ctx: Researcher, db: DbDep
) -> dict[str, Any]:
    item = service.review_item(db, ctx, lead_id, item_id, body.status)
    return ok(item.model_dump(mode="json"))
