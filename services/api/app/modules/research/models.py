"""FR-LEAD-004/009: research runs and the dated, sourced facts they collect (research_items)."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin, TimestampMixin

_KEYS = (
    "'industry','employee_count','country','company_domain',"
    "'job_title','stated_need','timing_signal','budget_signal'"
)


class ResearchRun(IdMixin, Base):
    __tablename__ = "research_runs"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_research_runs_id_tenant"),
        ForeignKeyConstraint(
            ["lead_id", "tenant_id"],
            ["leads.id", "leads.tenant_id"],
            name="fk_research_runs_lead_tenant",
            ondelete="CASCADE",
        ),
        Index("ix_research_runs_lead", "tenant_id", "lead_id", "started_at"),
        CheckConstraint(
            "status IN ('running', 'completed', 'partial', 'failed')", name="status_valid"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="running")
    adapters_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    requested_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ResearchItem(IdMixin, TimestampMixin, Base):
    __tablename__ = "research_items"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_research_items_id_tenant"),
        UniqueConstraint(
            "tenant_id", "lead_id", "fact_key", "source_uri", name="uq_research_items_fact_source"
        ),
        ForeignKeyConstraint(
            ["lead_id", "tenant_id"],
            ["leads.id", "leads.tenant_id"],
            name="fk_research_items_lead_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["run_id", "tenant_id"],
            ["research_runs.id", "research_runs.tenant_id"],
            name="fk_research_items_run_tenant",
            ondelete="SET NULL (run_id)",
        ),
        Index("ix_research_items_lead", "tenant_id", "lead_id"),
        CheckConstraint(f"fact_key IN ({_KEYS})", name="fact_key_allowed"),
        CheckConstraint(
            "status IN ('unverified', 'verified', 'rejected', 'withdrawn')", name="status_valid"
        ),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    fact_key: Mapped[str] = mapped_column(Text, nullable=False)
    value_json: Mapped[Any] = mapped_column(JSONB, nullable=False)
    excerpt: Mapped[str | None] = mapped_column(Text)
    source_class: Mapped[str] = mapped_column(Text, nullable=False)
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    adapter_version: Mapped[str] = mapped_column(Text, nullable=False)
    source_uri: Mapped[str] = mapped_column(Text, nullable=False)
    observed_at: Mapped[date | None] = mapped_column(Date)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)
    extraction_method: Mapped[str] = mapped_column(Text, nullable=False)
    rights_basis: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="unverified")
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
