"""FR-LEAD-008/009: ICP versions, append-only lead scores and human overrides."""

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
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin


class IcpProfile(IdMixin, Base):
    """One immutable row per version; exactly one active version per business."""

    __tablename__ = "icp_profiles"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_icp_profiles_id_tenant"),
        UniqueConstraint("tenant_id", "business_id", "version", name="uq_icp_profiles_version"),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_icp_profiles_business_tenant",
            ondelete="CASCADE",
        ),
        Index(
            "uq_icp_profiles_active",
            "tenant_id",
            "business_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
        CheckConstraint("status IN ('active', 'archived')", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    rules_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    score_weights_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class LeadScore(IdMixin, Base):
    """FR-LEAD-009: append-only score history (a trigger rejects UPDATE)."""

    __tablename__ = "lead_scores"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_lead_scores_id_tenant"),
        ForeignKeyConstraint(
            ["lead_id", "tenant_id"],
            ["leads.id", "leads.tenant_id"],
            name="fk_lead_scores_lead_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["icp_profile_id", "tenant_id"],
            ["icp_profiles.id", "icp_profiles.tenant_id"],
            name="fk_lead_scores_icp_tenant",
        ),
        Index("ix_lead_scores_lead", "tenant_id", "lead_id", "created_at"),
        CheckConstraint(
            "result IN ('qualified', 'needs_research', 'not_qualified', 'excluded')",
            name="result_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    icp_profile_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    rule_version: Mapped[int] = mapped_column(Integer, nullable=False)
    engine_version: Mapped[str] = mapped_column(Text, nullable=False)
    score: Mapped[int] = mapped_column(Integer, nullable=False)
    scale: Mapped[int] = mapped_column(Integer, nullable=False)
    confidence: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    criteria_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    missing_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    reason_codes: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    exclusions_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    missing_potential: Mapped[Decimal] = mapped_column(Numeric(6, 2), nullable=False)
    as_of: Mapped[date] = mapped_column(Date, nullable=False)
    input_hash: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_hash: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )


class ScoreOverride(IdMixin, Base):
    """FR-LEAD-009 human override with reason (append-only)."""

    __tablename__ = "score_overrides"
    __table_args__ = (
        ForeignKeyConstraint(
            ["score_id", "tenant_id"],
            ["lead_scores.id", "lead_scores.tenant_id"],
            name="fk_score_overrides_score_tenant",
            ondelete="CASCADE",
        ),
        Index("ix_score_overrides_score", "tenant_id", "score_id", "created_at"),
        CheckConstraint(
            "result IN ('qualified', 'needs_research', 'not_qualified', 'excluded')",
            name="result_valid",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False
    )
    score_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    lead_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_result: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    # Set when a person's override on an earlier score is kept for a newer score.
    carried_from_score_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.clock_timestamp()
    )
