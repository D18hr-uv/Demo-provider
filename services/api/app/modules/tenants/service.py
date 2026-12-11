"""Tenant use cases (FR-TEN-001/002/005)."""

import uuid

from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.tenants import repository
from app.modules.tenants.models import Membership, Tenant, Workspace
from app.modules.tenants.schemas import TenantCreate, TenantOut, TenantUpdate

DEFAULT_WORKSPACE_NAME = "Main workspace"
NOT_FOUND = AppError("NOT_FOUND", "Resource not found.", 404)


def create_tenant(db: Session, owner_id: uuid.UUID, data: TenantCreate) -> TenantOut:
    tenant = Tenant(**data.model_dump())
    db.add(tenant)
    db.flush()
    db.add(Membership(tenant_id=tenant.id, user_id=owner_id, role="owner"))
    workspace = Workspace(tenant_id=tenant.id, name=DEFAULT_WORKSPACE_NAME)
    db.add(workspace)
    db.flush()
    db.refresh(tenant)
    return to_out(tenant, "owner", workspace.id)


def to_out(tenant: Tenant, role: str, default_workspace_id: uuid.UUID | None) -> TenantOut:
    return TenantOut(
        id=tenant.id,
        name=tenant.name,
        status=tenant.status,
        region_code=tenant.region_code,
        default_timezone=tenant.default_timezone,
        locale=tenant.locale,
        jurisdiction=tenant.jurisdiction,
        role=role,
        default_workspace_id=default_workspace_id,
    )


def list_tenants(db: Session, user_id: uuid.UUID) -> list[TenantOut]:
    out = []
    for tenant, role in repository.tenants_for_user(db, user_id):
        ws = repository.default_workspace(db, tenant.id)
        out.append(to_out(tenant, role, ws.id if ws else None))
    return out


def get_tenant(db: Session, tenant_id: uuid.UUID, role: str) -> TenantOut:
    tenant = repository.get_tenant(db, tenant_id)
    if tenant is None:
        raise NOT_FOUND
    ws = repository.default_workspace(db, tenant_id)
    return to_out(tenant, role, ws.id if ws else None)


def update_tenant(db: Session, tenant_id: uuid.UUID, role: str, data: TenantUpdate) -> TenantOut:
    tenant = repository.get_tenant(db, tenant_id)
    if tenant is None:
        raise NOT_FOUND
    for field, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(tenant, field, value)
    db.flush()
    db.refresh(tenant)
    return get_tenant(db, tenant_id, role)
