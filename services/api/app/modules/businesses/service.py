"""Business profile use cases (FR-BIZ-001)."""

import uuid

from sqlalchemy.orm import Session

from app.modules.businesses import repository
from app.modules.businesses.models import BusinessProfile
from app.modules.businesses.schemas import BusinessCreate, BusinessOut, BusinessUpdate
from app.modules.tenants import repository as tenant_repository
from app.modules.tenants.service import NOT_FOUND


def create_business(db: Session, tenant_id: uuid.UUID, data: BusinessCreate) -> BusinessOut:
    if data.workspace_id is None:
        workspace = tenant_repository.default_workspace(db, tenant_id)
    else:
        workspace = tenant_repository.get_workspace(db, tenant_id, data.workspace_id)
    if workspace is None:
        raise NOT_FOUND
    fields = data.model_dump(exclude={"workspace_id"})
    business = repository.add(
        db, BusinessProfile(tenant_id=tenant_id, workspace_id=workspace.id, **fields)
    )
    return BusinessOut.model_validate(business)


def list_businesses(db: Session, tenant_id: uuid.UUID) -> list[BusinessOut]:
    return [BusinessOut.model_validate(b) for b in repository.list_for_tenant(db, tenant_id)]


def get_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> BusinessOut:
    business = repository.get_for_tenant(db, tenant_id, business_id)
    if business is None:
        raise NOT_FOUND
    return BusinessOut.model_validate(business)


def update_business(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID, data: BusinessUpdate
) -> BusinessOut:
    business = repository.get_for_tenant(db, tenant_id, business_id)
    if business is None:
        raise NOT_FOUND
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(business, field, value)
    business.version = business.version + 1
    db.flush()
    db.refresh(business)
    return BusinessOut.model_validate(business)
