"""Tenant context: resolved from the caller's membership, selected by X-Tenant-ID (FR-TEN-003)."""

import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header

from app.core.errors import AppError
from app.core.permissions import role_has
from app.modules.identity.dependencies import CurrentUserDep, DbDep
from app.modules.tenants import repository
from app.modules.tenants.service import NOT_FOUND


@dataclass(frozen=True)
class TenantContext:
    tenant_id: uuid.UUID
    user_id: uuid.UUID
    role: str


def get_tenant_context(
    user: CurrentUserDep,
    db: DbDep,
    x_tenant_id: Annotated[str | None, Header()] = None,
) -> TenantContext:
    if not x_tenant_id:
        raise AppError("TENANT_REQUIRED", "Select a tenant (X-Tenant-ID header).", 400)
    try:
        tenant_id = uuid.UUID(x_tenant_id)
    except ValueError:
        raise NOT_FOUND from None
    membership = repository.active_membership(db, tenant_id, user.id)
    if membership is None:
        raise NOT_FOUND  # never reveal whether another tenant exists
    return TenantContext(tenant_id=tenant_id, user_id=user.id, role=membership.role)


TenantContextDep = Annotated[TenantContext, Depends(get_tenant_context)]


def require_permission(permission: str) -> Callable[[TenantContext], TenantContext]:
    def checker(ctx: TenantContextDep) -> TenantContext:
        if not role_has(ctx.role, permission):
            raise AppError("FORBIDDEN", "You do not have permission for this action.", 403)
        return ctx

    return checker
