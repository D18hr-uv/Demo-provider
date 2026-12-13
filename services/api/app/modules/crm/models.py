"""FR-CRM-001/003, FR-LEAD-002: companies, contacts, lead sources, leads, pipeline, activities.

Every table is tenant scoped; references between them are composite (id, tenant_id) so a row can
never point into another tenant.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import IdMixin, TimestampMixin


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )


class Company(IdMixin, TimestampMixin, Base):
    __tablename__ = "companies"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_companies_id_tenant"),
        Index(
            "uq_companies_tenant_domain",
            "tenant_id",
            "domain_norm",
            unique=True,
            postgresql_where=text("domain_norm IS NOT NULL"),
        ),
        Index("ix_companies_tenant_name_key", "tenant_id", "name_key"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    name_key: Mapped[str] = mapped_column(Text, nullable=False)
    domain_norm: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    size_band: Mapped[str | None] = mapped_column(Text)
    industry: Mapped[str | None] = mapped_column(Text)


class Contact(IdMixin, TimestampMixin, Base):
    __tablename__ = "contacts"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_contacts_id_tenant"),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_contacts_company_tenant",
            ondelete="SET NULL (company_id)",
        ),
        Index(
            "uq_contacts_tenant_email",
            "tenant_id",
            "email_norm",
            unique=True,
            postgresql_where=text("email_norm IS NOT NULL"),
        ),
        Index(
            "uq_contacts_tenant_phone",
            "tenant_id",
            "phone_e164",
            unique=True,
            postgresql_where=text("phone_e164 IS NOT NULL"),
        ),
        Index("ix_contacts_tenant_name_key", "tenant_id", "name_key"),
        CheckConstraint(
            "email_norm IS NOT NULL OR phone_e164 IS NOT NULL", name="contact_method_present"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    full_name: Mapped[str] = mapped_column(Text, nullable=False)
    name_key: Mapped[str] = mapped_column(Text, nullable=False)
    email_norm: Mapped[str | None] = mapped_column(Text)
    phone_e164: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    country: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    data_classification: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="personal"
    )

    company: Mapped[Company | None] = relationship(viewonly=True, lazy="joined")


class LeadSource(IdMixin, TimestampMixin, Base):
    """FR-LEAD-002 source lineage: one row per import batch or manual entry."""

    __tablename__ = "lead_sources"
    __table_args__ = (UniqueConstraint("id", "tenant_id", name="uq_lead_sources_id_tenant"),)

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    provenance_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class PipelineStage(IdMixin, TimestampMixin, Base):
    __tablename__ = "pipeline_stages"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_pipeline_stages_id_tenant"),
        UniqueConstraint("tenant_id", "pipeline_code", "code", name="uq_pipeline_stages_code"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    pipeline_code: Mapped[str] = mapped_column(Text, nullable=False, server_default="default")
    code: Mapped[str] = mapped_column(Text, nullable=False)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    order_no: Mapped[int] = mapped_column(Integer, nullable=False)
    is_terminal: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    rules_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class Lead(IdMixin, TimestampMixin, Base):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_leads_id_tenant"),
        UniqueConstraint("tenant_id", "contact_id", name="uq_leads_tenant_contact"),
        ForeignKeyConstraint(
            ["contact_id", "tenant_id"],
            ["contacts.id", "contacts.tenant_id"],
            name="fk_leads_contact_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["company_id", "tenant_id"],
            ["companies.id", "companies.tenant_id"],
            name="fk_leads_company_tenant",
            ondelete="SET NULL (company_id)",
        ),
        ForeignKeyConstraint(
            ["source_id", "tenant_id"],
            ["lead_sources.id", "lead_sources.tenant_id"],
            name="fk_leads_source_tenant",
        ),
        ForeignKeyConstraint(
            ["stage_id", "tenant_id"],
            ["pipeline_stages.id", "pipeline_stages.tenant_id"],
            name="fk_leads_stage_tenant",
        ),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_leads_business_tenant",
            ondelete="SET NULL (business_id)",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    business_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    contact_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    source_ref: Mapped[str | None] = mapped_column(Text)
    stage_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    jurisdiction: Mapped[str | None] = mapped_column(Text)
    # Denormalised pointer to the newest lead_scores row and its effective result (after any
    # human override) so the lead list can filter without re-deriving history.
    latest_score_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    qualification: Mapped[str | None] = mapped_column(Text, index=True)

    contact: Mapped[Contact] = relationship(viewonly=True, lazy="joined")
    company: Mapped[Company | None] = relationship(viewonly=True, lazy="joined")
    source: Mapped[LeadSource] = relationship(viewonly=True, lazy="joined")
    stage: Mapped[PipelineStage] = relationship(viewonly=True, lazy="joined")


class Activity(IdMixin, Base):
    """FR-CRM-003 unified timeline. Append-only (a trigger rejects UPDATE)."""

    __tablename__ = "activities"
    __table_args__ = (
        Index("ix_activities_entity", "tenant_id", "entity_type", "entity_id", "occurred_at"),
        CheckConstraint(
            "actor_type IN ('user', 'system', 'agent', 'contact', 'visitor')",
            name="actor_type_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    activity_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_type: Mapped[str] = mapped_column(Text, nullable=False)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    ref_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class FollowUpTask(IdMixin, Base):
    """P10-07 a follow-up a person approved from a demo report. One per source."""

    __tablename__ = "follow_up_tasks"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "source_type", "source_ref", name="uq_follow_up_tasks_source"
        ),
        CheckConstraint("status IN ('open', 'done')", name="status_valid"),
        Index("ix_follow_up_tasks_lead", "tenant_id", "lead_id", "due_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    lead_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("leads.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
