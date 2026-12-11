import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.qualification import service
from app.modules.qualification.rules import IcpSave
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["qualification"])
IcpReader = Annotated[TenantContext, Depends(require_permission("icp.read"))]
IcpManager = Annotated[TenantContext, Depends(require_permission("icp.manage"))]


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
