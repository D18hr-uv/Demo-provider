"""FR-LEAD-008/009: ICP versions, append-only lead scores and human overrides."""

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
