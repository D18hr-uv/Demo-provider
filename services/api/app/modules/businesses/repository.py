"""Every query is scoped by tenant_id (FR-TEN-003)."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.businesses.models import BusinessProfile


def list_for_tenant(db: Session, tenant_id: uuid.UUID) -> list[BusinessProfile]:
    return list(
        db.scalars(
            select(BusinessProfile)
            .where(BusinessProfile.tenant_id == tenant_id)
            .order_by(BusinessProfile.display_name, BusinessProfile.id)
        )
    )


def get_for_tenant(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> BusinessProfile | None:
    return db.scalar(
        select(BusinessProfile).where(
            BusinessProfile.tenant_id == tenant_id, BusinessProfile.id == business_id
        )
    )


def add(db: Session, business: BusinessProfile) -> BusinessProfile:
    db.add(business)
    db.flush()
    db.refresh(business)
    return business
