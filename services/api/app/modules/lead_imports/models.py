"""FR-LEAD-001: CSV import batches and their rows (raw values kept for the row report)."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin, TimestampMixin

IMPORT_STATUSES = ("uploaded", "previewed", "committed", "rolled_back", "cancelled")
OUTCOMES = ("pending", "new", "invalid", "duplicate_existing", "duplicate_in_file", "review")


class LeadImport(IdMixin, TimestampMixin, Base):
    __tablename__ = "lead_imports"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_lead_imports_id_tenant"),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_lead_imports_business_tenant",
            ondelete="SET NULL (business_id)",
        ),
        CheckConstraint(f"status IN {IMPORT_STATUSES!r}", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(Text, nullable=False, index=True)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    delimiter: Mapped[str] = mapped_column(Text, nullable=False)
    headers: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    row_count: Mapped[int] = mapped_column(Integer, nullable=False)
    mapping: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    suggested_mapping: Mapped[dict[str, str]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    warnings: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    summary: Mapped[dict[str, int]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="uploaded")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    committed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    source_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class LeadImportRow(IdMixin, Base):
    __tablename__ = "lead_import_rows"
    __table_args__ = (
        UniqueConstraint("import_id", "row_no", name="uq_lead_import_rows_row"),
        ForeignKeyConstraint(
            ["import_id", "tenant_id"],
            ["lead_imports.id", "lead_imports.tenant_id"],
            name="fk_lead_import_rows_import_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint(f"outcome IN {OUTCOMES!r}", name="outcome_valid"),
        CheckConstraint(
            "decision IS NULL OR decision IN ('create', 'skip')", name="decision_valid"
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    import_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    row_no: Mapped[int] = mapped_column(Integer, nullable=False)
    raw: Mapped[dict[str, str]] = mapped_column(JSONB, nullable=False)
    values: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    errors: Mapped[list[dict[str, str]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )
    outcome: Mapped[str] = mapped_column(Text, nullable=False, server_default="pending")
    match: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    decision: Mapped[str | None] = mapped_column(Text)
    formula_like: Mapped[bool] = mapped_column(nullable=False, server_default=text("false"))
    result: Mapped[str | None] = mapped_column(Text)
    created_lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_company_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
