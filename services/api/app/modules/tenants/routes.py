import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.envelope import ok
from app.core.errors import not_found
from app.modules.identity.dependencies import CurrentUserDep, DbDep
from app.modules.tenants import service
from app.modules.tenants.dependencies import TenantContext, require_permission
from app.modules.tenants.schemas import TenantCreate, TenantUpdate

router = APIRouter(prefix="/tenants", tags=["tenants"])


def _same_tenant(path_id: uuid.UUID, ctx: TenantContext) -> None:
    if path_id != ctx.tenant_id:
        raise not_found()


@router.post("", status_code=201)
def create_tenant(body: TenantCreate, user: CurrentUserDep, db: DbDep) -> dict[str, Any]:
    return ok(service.create_tenant(db, user.id, body).model_dump(mode="json"))


@router.get("")
def list_tenants(user: CurrentUserDep, db: DbDep) -> dict[str, Any]:
    return ok([t.model_dump(mode="json") for t in service.list_tenants(db, user.id)])


@router.get("/{tenant_id}")
def get_tenant(
    tenant_id: uuid.UUID,
    ctx: Annotated[TenantContext, Depends(require_permission("tenant.read"))],
    db: DbDep,
) -> dict[str, Any]:
    _same_tenant(tenant_id, ctx)
    return ok(service.get_tenant(db, ctx.tenant_id, ctx.role).model_dump(mode="json"))


@router.patch("/{tenant_id}")
def update_tenant(
    tenant_id: uuid.UUID,
    body: TenantUpdate,
    ctx: Annotated[TenantContext, Depends(require_permission("tenant.update"))],
    db: DbDep,
) -> dict[str, Any]:
    _same_tenant(tenant_id, ctx)
    return ok(service.update_tenant(db, ctx.tenant_id, ctx.role, body).model_dump(mode="json"))
