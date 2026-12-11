import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.qualification import service
from app.modules.qualification.rules import IcpSave
from app.modules.qualification.schemas import OverrideIn
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["qualification"])
IcpReader = Annotated[TenantContext, Depends(require_permission("icp.read"))]
IcpManager = Annotated[TenantContext, Depends(require_permission("icp.manage"))]
LeadReader = Annotated[TenantContext, Depends(require_permission("lead.read"))]
Overrider = Annotated[TenantContext, Depends(require_permission("lead.score_override"))]
Qualifier = Annotated[TenantContext, Depends(require_permission("lead.qualify"))]


@router.get("/businesses/{business_id}/icp")
def get_icp(business_id: uuid.UUID, ctx: IcpReader, db: DbDep) -> dict[str, Any]:
    icp = service.get_icp(db, ctx.tenant_id, business_id)
    return ok(icp.model_dump(mode="json") if icp else None)


@router.post("/businesses/{business_id}/icp", status_code=201)
def save_icp(business_id: uuid.UUID, body: IcpSave, ctx: IcpManager, db: DbDep) -> dict[str, Any]:
    return ok(service.save_icp(db, ctx, business_id, body).model_dump(mode="json"))


@router.get("/businesses/{business_id}/icp/versions")
def list_versions(business_id: uuid.UUID, ctx: IcpReader, db: DbDep) -> dict[str, Any]:
    return ok(
        [v.model_dump(mode="json") for v in service.list_versions(db, ctx.tenant_id, business_id)]
    )


@router.post("/leads/{lead_id}/qualify", status_code=201)
def qualify(lead_id: uuid.UUID, ctx: Qualifier, db: DbDep, response: Response) -> dict[str, Any]:
    score, created = service.qualify(db, ctx, lead_id)
    if not created:
        response.status_code = 200
    return ok(score.model_dump(mode="json"))


@router.get("/leads/{lead_id}/scores")
def list_scores(lead_id: uuid.UUID, ctx: LeadReader, db: DbDep) -> dict[str, Any]:
    return ok([s.model_dump(mode="json") for s in service.list_scores(db, ctx.tenant_id, lead_id)])


@router.post("/leads/{lead_id}/scores/{score_id}/override", status_code=201)
def override(
    lead_id: uuid.UUID, score_id: uuid.UUID, body: OverrideIn, ctx: Overrider, db: DbDep
) -> dict[str, Any]:
    return ok(service.override(db, ctx, lead_id, score_id, body).model_dump(mode="json"))
