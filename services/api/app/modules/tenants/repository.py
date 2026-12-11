import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.tenants.models import Membership, Tenant, Workspace


def active_membership(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> Membership | None:
    return db.scalar(
        select(Membership)
        .join(Tenant, Tenant.id == Membership.tenant_id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
            Membership.status == "active",
            Tenant.status == "active",
        )
    )


def get_tenant(db: Session, tenant_id: uuid.UUID) -> Tenant | None:
    return db.get(Tenant, tenant_id)


def default_workspace(db: Session, tenant_id: uuid.UUID) -> Workspace | None:
    return db.scalar(
        select(Workspace)
        .where(Workspace.tenant_id == tenant_id, Workspace.status == "active")
        .order_by(Workspace.created_at, Workspace.id)
        .limit(1)
    )


def get_workspace(db: Session, tenant_id: uuid.UUID, workspace_id: uuid.UUID) -> Workspace | None:
    return db.scalar(
        select(Workspace).where(Workspace.tenant_id == tenant_id, Workspace.id == workspace_id)
    )


def tenants_for_user(db: Session, user_id: uuid.UUID) -> list[tuple[Tenant, str]]:
    rows = db.execute(
        select(Tenant, Membership.role)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Membership.user_id == user_id, Membership.status == "active")
        .order_by(Tenant.name, Tenant.id)
    ).all()
    return [(t, r) for t, r in rows]
