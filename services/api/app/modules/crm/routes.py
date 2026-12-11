import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query

from app.core.envelope import meta, ok
from app.modules.crm import service
from app.modules.crm.schemas import LeadCreate, LeadUpdate
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["crm"])
Reader = Annotated[TenantContext, Depends(require_permission("lead.read"))]
Writer = Annotated[TenantContext, Depends(require_permission("lead.write"))]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


@router.get("/pipeline/stages")
def pipeline_stages(ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok([s.model_dump(mode="json") for s in service.list_stages(db, ctx.tenant_id)])


@router.get("/leads")
def list_leads(
    ctx: Reader,
    db: DbDep,
    q: Annotated[str | None, Query(max_length=200)] = None,
    stage: str | None = None,
    owner_id: uuid.UUID | None = None,
    source_id: uuid.UUID | None = None,
    result: Literal["qualified", "needs_research", "not_qualified", "excluded", "unscored"]
    | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> dict[str, Any]:
    items, total = service.list_leads(
        db, ctx.tenant_id, q, stage, owner_id, source_id, limit, offset, result
    )
    return {
        "data": [i.model_dump(mode="json") for i in items],
        "meta": {**meta(), "total": total, "limit": limit, "offset": offset},
    }


@router.post("/leads", status_code=201)
def create_lead(body: LeadCreate, ctx: Writer, db: DbDep) -> dict[str, Any]:
    return ok(service.create_lead(db, ctx, body).model_dump(mode="json"))


@router.get("/leads/{lead_id}")
def get_lead(lead_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.get_lead(db, ctx.tenant_id, lead_id).model_dump(mode="json"))


@router.patch("/leads/{lead_id}")
def update_lead(lead_id: uuid.UUID, body: LeadUpdate, ctx: Writer, db: DbDep) -> dict[str, Any]:
    return ok(service.update_lead(db, ctx, lead_id, body).model_dump(mode="json"))


@router.get("/leads/{lead_id}/timeline")
def lead_timeline(lead_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok([a.model_dump(mode="json") for a in service.timeline(db, ctx.tenant_id, lead_id)])


@router.get("/contacts")
def list_contacts(ctx: Reader, db: DbDep, limit: Limit = 50, offset: Offset = 0) -> dict[str, Any]:
    items = service.list_contacts(db, ctx.tenant_id, limit, offset)
    return ok([c.model_dump(mode="json") for c in items])


@router.get("/companies")
def list_companies(ctx: Reader, db: DbDep, limit: Limit = 50, offset: Offset = 0) -> dict[str, Any]:
    items = service.list_companies(db, ctx.tenant_id, limit, offset)
    return ok([c.model_dump(mode="json") for c in items])


@router.get("/members")
def list_members(ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.list_members(db, ctx.tenant_id))
