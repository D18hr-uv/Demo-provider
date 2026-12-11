import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.envelope import ok
from app.modules.businesses import service
from app.modules.businesses.schemas import BusinessCreate, BusinessUpdate
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(prefix="/businesses", tags=["businesses"])

Reader = Annotated[TenantContext, Depends(require_permission("business.read"))]
Writer = Annotated[TenantContext, Depends(require_permission("business.write"))]


@router.post("", status_code=201)
def create_business(body: BusinessCreate, ctx: Writer, db: DbDep) -> dict[str, Any]:
    return ok(service.create_business(db, ctx.tenant_id, body).model_dump(mode="json"))


@router.get("")
def list_businesses(ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok([b.model_dump(mode="json") for b in service.list_businesses(db, ctx.tenant_id)])


@router.get("/{business_id}")
def get_business(business_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.get_business(db, ctx.tenant_id, business_id).model_dump(mode="json"))


@router.patch("/{business_id}")
def update_business(
    business_id: uuid.UUID, body: BusinessUpdate, ctx: Writer, db: DbDep
) -> dict[str, Any]:
    return ok(service.update_business(db, ctx.tenant_id, business_id, body).model_dump(mode="json"))
