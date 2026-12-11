"""FR-BIZ-003, FR-LEAD-008/009: ICP versions, scoring and overrides (tenant scoped)."""

import uuid

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.errors import not_found
from app.modules.businesses.models import BusinessProfile
from app.modules.qualification.models import IcpProfile
from app.modules.qualification.rules import IcpRules, IcpSave, check_rules
from app.modules.qualification.schemas import IcpOut
from app.modules.tenants.dependencies import TenantContext

# --- ICP versions --------------------------------------------------------------------------------


def _require_business(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID, lock: bool = False
) -> BusinessProfile:
    stmt = select(BusinessProfile).where(
        BusinessProfile.id == business_id, BusinessProfile.tenant_id == tenant_id
    )
    if lock:
        stmt = stmt.with_for_update()
    business = db.scalar(stmt)
    if business is None:
        raise not_found()
    return business


def rules_of(icp: IcpProfile) -> IcpRules:
    return IcpRules.model_validate({**icp.rules_json, "weights": icp.score_weights_json})


def icp_out(icp: IcpProfile) -> IcpOut:
    return IcpOut(
        id=icp.id,
        business_id=icp.business_id,
        name=icp.name,
        version=icp.version,
        status=icp.status,
        rules=rules_of(icp).model_dump(mode="json"),
        created_by=icp.created_by,
        created_at=icp.created_at,
    )


def active_icp(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> IcpProfile | None:
    return db.scalar(
        select(IcpProfile).where(
            IcpProfile.tenant_id == tenant_id,
            IcpProfile.business_id == business_id,
            IcpProfile.status == "active",
        )
    )


def get_icp(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> IcpOut | None:
    _require_business(db, tenant_id, business_id)
    icp = active_icp(db, tenant_id, business_id)
    return icp_out(icp) if icp else None


def list_versions(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> list[IcpOut]:
    _require_business(db, tenant_id, business_id)
    rows = db.scalars(
        select(IcpProfile)
        .where(IcpProfile.tenant_id == tenant_id, IcpProfile.business_id == business_id)
        .order_by(IcpProfile.version.desc())
    )
    return [icp_out(r) for r in rows]


def save_icp(db: Session, ctx: TenantContext, business_id: uuid.UUID, body: IcpSave) -> IcpOut:
    """Every save is a new immutable version that becomes active (FR-LEAD-009 rule version)."""
    check_rules(body)
    _require_business(db, ctx.tenant_id, business_id, lock=True)
    latest = db.scalar(
        select(func.max(IcpProfile.version)).where(
            IcpProfile.tenant_id == ctx.tenant_id, IcpProfile.business_id == business_id
        )
    )
    db.execute(
        update(IcpProfile)
        .where(
            IcpProfile.tenant_id == ctx.tenant_id,
            IcpProfile.business_id == business_id,
            IcpProfile.status == "active",
        )
        .values(status="archived")
    )
    data = body.model_dump(mode="json", exclude={"name", "weights"})
    icp = IcpProfile(
        tenant_id=ctx.tenant_id,
        business_id=business_id,
        name=body.name,
        version=(latest or 0) + 1,
        status="active",
        rules_json=data,
        score_weights_json=body.weights.model_dump(),
        created_by=ctx.user_id,
    )
    db.add(icp)
    db.flush()
    db.refresh(icp)
    return icp_out(icp)
