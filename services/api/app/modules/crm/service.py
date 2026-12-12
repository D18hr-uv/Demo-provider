"""FR-CRM-001/003, FR-LEAD-002/006: CRM records, pipeline, timeline (all tenant scoped)."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.businesses.models import BusinessProfile
from app.modules.crm import normalize
from app.modules.crm.models import Activity, Company, Contact, Lead, LeadSource, PipelineStage
from app.modules.crm.schemas import (
    ActivityOut,
    CompanyOut,
    ContactOut,
    LatestScoreOut,
    LeadCreate,
    LeadOut,
    LeadUpdate,
    PipelineStageOut,
    SourceOut,
    StageOut,
)
from app.modules.identity.models import User
from app.modules.qualification.models import LeadScore
from app.modules.tenants.dependencies import TenantContext
from app.modules.tenants.models import Membership, Tenant

DEFAULT_STAGES: tuple[tuple[str, str, bool], ...] = (
    ("new", "New", False),
    ("researched", "Researched", False),
    ("qualified", "Qualified", False),
    ("contacted", "Contacted", False),
    ("engaged", "Engaged", False),
    ("discovery", "Discovery", False),
    ("meeting", "Meeting/Demo", False),
    ("opportunity", "Opportunity", False),
    ("proposal", "Proposal/Negotiation", False),
    ("won", "Won", True),
    ("lost", "Lost", True),
    ("nurture", "Nurture", False),
)


# --- pipeline ------------------------------------------------------------------------------


def ensure_pipeline(db: Session, tenant_id: uuid.UUID) -> list[PipelineStage]:
    """Default stages are created on first use; concurrent callers cannot duplicate them."""
    db.execute(
        insert(PipelineStage)
        .values(
            [
                {"tenant_id": tenant_id, "code": c, "label": lbl, "order_no": i, "is_terminal": t}
                for i, (c, lbl, t) in enumerate(DEFAULT_STAGES)
            ]
        )
        .on_conflict_do_nothing(constraint="uq_pipeline_stages_code")
    )
    return list(
        db.scalars(
            select(PipelineStage)
            .where(PipelineStage.tenant_id == tenant_id)
            .order_by(PipelineStage.order_no)
        )
    )


def stage_by_code(db: Session, tenant_id: uuid.UUID, code: str) -> PipelineStage:
    for stage in ensure_pipeline(db, tenant_id):
        if stage.code == code:
            return stage
    raise AppError(
        "STAGE_INVALID",
        "Choose one of the pipeline stages.",
        422,
        [{"code": "STAGE_INVALID", "field": "stage_code", "message": "Unknown stage."}],
    )


def list_stages(db: Session, tenant_id: uuid.UUID) -> list[PipelineStageOut]:
    return [
        PipelineStageOut(
            id=s.id, code=s.code, label=s.label, order_no=s.order_no, is_terminal=s.is_terminal
        )
        for s in ensure_pipeline(db, tenant_id)
    ]


# --- activities ------------------------------------------------------------------------------


def record_activity(
    db: Session,
    tenant_id: uuid.UUID,
    entity_type: str,
    entity_id: uuid.UUID,
    activity_type: str,
    actor_id: uuid.UUID | None,
    summary: str,
    ref_id: uuid.UUID | None = None,
    details: dict[str, Any] | None = None,
    actor_type: str | None = None,
) -> Activity:
    activity = Activity(
        tenant_id=tenant_id,
        entity_type=entity_type,
        entity_id=entity_id,
        activity_type=activity_type,
        actor_type=actor_type or ("user" if actor_id else "system"),
        actor_id=actor_id,
        summary=summary,
        ref_id=ref_id,
        details=details or {},
    )
    db.add(activity)
    db.flush()
    return activity


# --- matching (exact, same tenant only) ---------------------------------------------------------


def find_contact(
    db: Session, tenant_id: uuid.UUID, email_norm: str | None, phone_e164: str | None
) -> tuple[Contact, str] | None:
    """Exact email match first, then exact phone. Returns the contact and the matched field."""
    for field, value, column in (
        ("email", email_norm, Contact.email_norm),
        ("phone", phone_e164, Contact.phone_e164),
    ):
        if value:
            found = db.scalar(
                select(Contact).where(Contact.tenant_id == tenant_id, column == value)
            )
            if found:
                return found, field
    return None


def find_company(
    db: Session, tenant_id: uuid.UUID, name: str | None, domain_norm: str | None
) -> Company | None:
    """Exact domain match; otherwise (no domain given) exact normalised name. A company with a
    different domain is a different company — never merged on name alone (FR-LEAD-006)."""
    if domain_norm:
        return db.scalar(
            select(Company).where(
                Company.tenant_id == tenant_id, Company.domain_norm == domain_norm
            )
        )
    if name:
        return db.scalar(
            select(Company)
            .where(Company.tenant_id == tenant_id, Company.name_key == normalize.company_key(name))
            .order_by(Company.created_at)
            .limit(1)
        )
    return None


def get_or_create_company(
    db: Session,
    tenant_id: uuid.UUID,
    name: str | None,
    domain_norm: str | None,
    country: str | None,
) -> tuple[Company | None, bool]:
    if not name and not domain_norm:
        return None, False
    found = find_company(db, tenant_id, name, domain_norm)
    if found:
        return found, False
    display = name or domain_norm or ""
    company = Company(
        tenant_id=tenant_id,
        name=display,
        name_key=normalize.company_key(display),
        domain_norm=domain_norm,
        country=country,
    )
    db.add(company)
    db.flush()
    return company, True


def lead_for_contact(db: Session, tenant_id: uuid.UUID, contact_id: uuid.UUID) -> Lead | None:
    return db.scalar(select(Lead).where(Lead.tenant_id == tenant_id, Lead.contact_id == contact_id))


def tenant_region(db: Session, tenant_id: uuid.UUID) -> str:
    return db.scalar(select(Tenant.region_code).where(Tenant.id == tenant_id)) or "IN"


def require_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID | None) -> None:
    if business_id is None:
        return
    exists = db.scalar(
        select(BusinessProfile.id).where(
            BusinessProfile.id == business_id, BusinessProfile.tenant_id == tenant_id
        )
    )
    if not exists:
        raise not_found()


# --- leads ----------------------------------------------------------------------------------------


def _owner_names(db: Session, ids: Sequence[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i}
    if not wanted:
        return {}
    return dict(db.execute(select(User.id, User.display_name).where(User.id.in_(wanted))).all())


def _company_out(c: Company | None) -> CompanyOut | None:
    if c is None:
        return None
    return CompanyOut(id=c.id, name=c.name, domain=c.domain_norm, country=c.country)


def contact_out(c: Contact) -> ContactOut:
    return ContactOut(
        id=c.id,
        full_name=c.full_name,
        email=c.email_norm,
        phone=c.phone_e164,
        title=c.title,
        country=c.country,
        company_id=c.company_id,
    )


def _scores(
    db: Session, leads: Sequence[Lead], tenant_id: uuid.UUID | None = None
) -> dict[uuid.UUID, LeadScore]:
    ids = [lead.latest_score_id for lead in leads if lead.latest_score_id]
    if not ids:
        return {}
    tenant = tenant_id or leads[0].tenant_id
    rows = db.scalars(select(LeadScore).where(LeadScore.id.in_(ids), LeadScore.tenant_id == tenant))
    return {s.id: s for s in rows}


def _latest(lead: Lead, scores: dict[uuid.UUID, LeadScore]) -> LatestScoreOut | None:
    s = scores.get(lead.latest_score_id) if lead.latest_score_id else None
    if s is None:
        return None
    return LatestScoreOut(
        id=s.id,
        score=s.score,
        scale=s.scale,
        confidence=float(s.confidence),
        result=s.result,
        effective_result=lead.qualification or s.result,
        rule_version=s.rule_version,
        created_at=s.created_at,
    )


def to_out(
    lead: Lead, owners: dict[uuid.UUID, str], scores: dict[uuid.UUID, LeadScore] | None = None
) -> LeadOut:
    return LeadOut(
        id=lead.id,
        business_id=lead.business_id,
        stage=StageOut(code=lead.stage.code, label=lead.stage.label),
        owner_id=lead.owner_id,
        owner_name=owners.get(lead.owner_id) if lead.owner_id else None,
        jurisdiction=lead.jurisdiction,
        contact=contact_out(lead.contact),
        company=_company_out(lead.company),
        source=SourceOut(
            id=lead.source.id,
            source_type=lead.source.source_type,
            provider=lead.source.provider,
            collected_at=lead.source.collected_at,
            provenance=lead.source.provenance_json,
        ),
        source_ref=lead.source_ref,
        latest_score=_latest(lead, scores or {}),
        created_at=lead.created_at,
        updated_at=lead.updated_at,
    )


def lead_out(db: Session, lead: Lead) -> LeadOut:
    db.refresh(lead)
    return to_out(lead, _owner_names(db, [lead.owner_id]), _scores(db, [lead]))


def duplicate_error(db: Session, tenant_id: uuid.UUID, contact: Contact, field: str) -> AppError:
    existing = lead_for_contact(db, tenant_id, contact.id)
    return AppError(
        "DUPLICATE_CONTACT",
        f"A contact with this {field} already exists.",
        409,
        [
            {
                "code": "EXISTING_LEAD",
                "field": field,
                "message": str(existing.id if existing else ""),
            }
        ],
    )


def create_lead(db: Session, ctx: TenantContext, body: LeadCreate) -> LeadOut:
    tenant_id = ctx.tenant_id
    require_business(db, tenant_id, body.business_id)
    try:
        phone = normalize.phone(body.phone, body.country or tenant_region(db, tenant_id))
    except ValueError as exc:
        raise AppError(
            "VALIDATION_ERROR",
            "The request is invalid.",
            422,
            [{"code": "PHONE_INVALID", "field": "phone", "message": str(exc)}],
        ) from None
    match = find_contact(db, tenant_id, body.email, phone)
    if match:
        raise duplicate_error(db, tenant_id, *match)
    company, _ = get_or_create_company(
        db, tenant_id, body.company_name, body.company_domain, body.country
    )
    contact = Contact(
        tenant_id=tenant_id,
        company_id=company.id if company else None,
        full_name=body.full_name,
        name_key=normalize.name_key(body.full_name),
        email_norm=body.email,
        phone_e164=phone,
        title=body.title,
        country=body.country,
        notes=body.notes,
    )
    db.add(contact)
    db.flush()
    source = LeadSource(
        tenant_id=tenant_id,
        source_type="manual",
        provider="user",
        provenance_json={"created_by": str(ctx.user_id), "channel": "web"},
    )
    db.add(source)
    db.flush()
    lead = Lead(
        tenant_id=tenant_id,
        business_id=body.business_id,
        company_id=contact.company_id,
        contact_id=contact.id,
        source_id=source.id,
        source_ref=None,
        stage_id=stage_by_code(db, tenant_id, "new").id,
        owner_id=ctx.user_id,
        jurisdiction=body.country,
    )
    db.add(lead)
    db.flush()
    record_activity(
        db, tenant_id, "lead", lead.id, "lead.created", ctx.user_id, "Lead created manually"
    )
    return lead_out(db, lead)


def require_lead(
    db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID, for_update: bool = False
) -> Lead:
    stmt = select(Lead).where(Lead.id == lead_id, Lead.tenant_id == tenant_id)
    if for_update:
        stmt = stmt.with_for_update(of=Lead)
    lead = db.scalar(stmt)
    if lead is None:
        raise not_found()
    return lead


def get_lead(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> LeadOut:
    from app.modules.qualification.service import evidence_changed  # avoids an import cycle

    lead = require_lead(db, tenant_id, lead_id)
    scores = _scores(db, [lead], tenant_id)
    out = to_out(lead, _owner_names(db, [lead.owner_id]), scores)
    if out.latest_score is not None and lead.latest_score_id in scores:
        out.latest_score.evidence_changed = evidence_changed(
            db, tenant_id, scores[lead.latest_score_id]
        )
    from app.modules.conversations.suppression import is_contact_suppressed

    out.suppressed = is_contact_suppressed(db, tenant_id, lead.contact, "email")
    return out


def list_leads(
    db: Session,
    tenant_id: uuid.UUID,
    q: str | None,
    stage: str | None,
    owner_id: uuid.UUID | None,
    source_id: uuid.UUID | None,
    limit: int,
    offset: int,
    result: str | None = None,
) -> tuple[list[LeadOut], int]:
    ensure_pipeline(db, tenant_id)
    conditions: list[Any] = [Lead.tenant_id == tenant_id]
    if q and q.strip():
        term = f"%{q.strip()}%"
        key = f"%{normalize.name_key(q)}%"
        conditions.append(
            or_(
                Contact.full_name.ilike(term),
                Contact.name_key.like(key),
                Contact.email_norm.ilike(term),
                Company.name.ilike(term),
                Company.name_key.like(key),
            )
        )
    if stage:
        conditions.append(PipelineStage.code == stage)
    if owner_id:
        conditions.append(Lead.owner_id == owner_id)
    if source_id:
        conditions.append(Lead.source_id == source_id)
    if result == "unscored":
        conditions.append(Lead.qualification.is_(None))
    elif result:
        conditions.append(Lead.qualification == result)
    base = (
        select(Lead.id)
        .join(Contact, (Contact.id == Lead.contact_id) & (Contact.tenant_id == Lead.tenant_id))
        .outerjoin(Company, (Company.id == Lead.company_id) & (Company.tenant_id == Lead.tenant_id))
        .join(
            PipelineStage,
            (PipelineStage.id == Lead.stage_id) & (PipelineStage.tenant_id == Lead.tenant_id),
        )
        .where(*conditions)
    )
    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    ids = list(
        db.scalars(base.order_by(Lead.created_at.desc(), Lead.id).limit(limit).offset(offset))
    )
    if not ids:
        return [], total
    by_id = {lead.id: lead for lead in db.scalars(select(Lead).where(Lead.id.in_(ids))).unique()}
    leads = [by_id[i] for i in ids]
    owners = _owner_names(db, [lead.owner_id for lead in leads])
    scores = _scores(db, leads)
    return [to_out(lead, owners, scores) for lead in leads], total


def _require_member(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID) -> str:
    row = db.execute(
        select(User.display_name)
        .join(Membership, Membership.user_id == User.id)
        .where(
            Membership.tenant_id == tenant_id,
            Membership.user_id == user_id,
            Membership.status == "active",
        )
    ).first()
    if row is None:
        raise AppError(
            "OWNER_INVALID",
            "The owner must be a member of this workspace.",
            422,
            [{"code": "OWNER_INVALID", "field": "owner_id", "message": "Not a member."}],
        )
    return str(row[0])


def move_stage(
    db: Session, tenant_id: uuid.UUID, lead: Lead, code: str, actor_id: uuid.UUID | None
) -> bool:
    """Move a lead to another stage and record it on the timeline (FR-CRM-003)."""
    new_stage = stage_by_code(db, tenant_id, code)
    old_stage = lead.stage
    if new_stage.id == old_stage.id:
        return False
    lead.stage_id = new_stage.id
    record_activity(
        db,
        tenant_id,
        "lead",
        lead.id,
        "lead.stage_changed",
        actor_id,
        f"Stage changed from {old_stage.label} to {new_stage.label}",
        details={"from": old_stage.code, "to": new_stage.code},
    )
    db.flush()
    db.expire(lead, ["stage"])
    return True


def update_lead(db: Session, ctx: TenantContext, lead_id: uuid.UUID, body: LeadUpdate) -> LeadOut:
    lead = require_lead(db, ctx.tenant_id, lead_id, for_update=True)
    fields = body.model_fields_set
    if "stage_code" in fields and body.stage_code is not None:
        move_stage(db, ctx.tenant_id, lead, body.stage_code, ctx.user_id)
    if "owner_id" in fields and body.owner_id != lead.owner_id:
        previous = lead.owner_id
        name = "nobody"
        if body.owner_id is not None:
            name = _require_member(db, ctx.tenant_id, body.owner_id)
        lead.owner_id = body.owner_id
        record_activity(
            db,
            ctx.tenant_id,
            "lead",
            lead.id,
            "lead.owner_changed",
            ctx.user_id,
            f"Assigned to {name}",
            details={
                "from": str(previous) if previous else None,
                "to": str(body.owner_id) if body.owner_id else None,
            },
        )
    db.flush()
    db.expire(lead)
    return lead_out(db, lead)


def timeline(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> list[ActivityOut]:
    require_lead(db, tenant_id, lead_id)
    rows = db.scalars(
        select(Activity)
        .where(
            Activity.tenant_id == tenant_id,
            Activity.entity_type == "lead",
            Activity.entity_id == lead_id,
        )
        .order_by(Activity.occurred_at, Activity.id)
    )
    return [
        ActivityOut(
            id=a.id,
            activity_type=a.activity_type,
            actor_type=a.actor_type,
            actor_id=a.actor_id,
            occurred_at=a.occurred_at,
            summary=a.summary,
            ref_id=a.ref_id,
            details=a.details,
        )
        for a in rows
    ]


def list_contacts(db: Session, tenant_id: uuid.UUID, limit: int, offset: int) -> list[ContactOut]:
    rows = db.scalars(
        select(Contact)
        .where(Contact.tenant_id == tenant_id)
        .order_by(Contact.full_name, Contact.id)
        .limit(limit)
        .offset(offset)
    )
    return [contact_out(c) for c in rows.unique()]


def list_companies(db: Session, tenant_id: uuid.UUID, limit: int, offset: int) -> list[CompanyOut]:
    rows = db.scalars(
        select(Company)
        .where(Company.tenant_id == tenant_id)
        .order_by(Company.name, Company.id)
        .limit(limit)
        .offset(offset)
    )
    return [c for c in (_company_out(x) for x in rows) if c is not None]


def list_members(db: Session, tenant_id: uuid.UUID) -> list[dict[str, str]]:
    """Active members of the tenant, for assigning lead owners (no emails exposed)."""
    rows = db.execute(
        select(User.id, User.display_name, Membership.role)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant_id, Membership.status == "active")
        .order_by(User.display_name, User.id)
    ).all()
    return [{"user_id": str(i), "display_name": n, "role": r} for i, n, r in rows]
