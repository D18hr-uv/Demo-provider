import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin, TimestampMixin


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )


class ProductService(IdMixin, TimestampMixin, Base):
    __tablename__ = "products_services"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_products_services_id_tenant"),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_products_services_business_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint("kind IN ('product', 'service')", name="kind_valid"),
        CheckConstraint("status IN ('active', 'retired')", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")


class PriceFact(IdMixin, TimestampMixin, Base):
    __tablename__ = "price_facts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["products_services.id", "products_services.tenant_id"],
            name="fk_price_facts_product_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint("amount >= 0", name="amount_non_negative"),
        CheckConstraint("currency ~ '^[A-Z]{3}$'", name="currency_iso"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="window_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    product_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    label: Mapped[str] = mapped_column(Text, nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2), nullable=False)
    currency: Mapped[str] = mapped_column(Text, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)


class Claim(IdMixin, TimestampMixin, Base):
    __tablename__ = "claims"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_claims_business_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["products_services.id", "products_services.tenant_id"],
            name="fk_claims_product_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint("kind IN ('approved', 'prohibited')", name="kind_valid"),
        CheckConstraint("status IN ('draft', 'active', 'retired')", name="status_valid"),
        CheckConstraint("kind = 'prohibited' OR evidence IS NOT NULL", name="evidence_required"),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name="window_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    product_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    text: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    evidence: Mapped[str | None] = mapped_column(Text)
    valid_from: Mapped[date] = mapped_column(Date, nullable=False)
    valid_to: Mapped[date | None] = mapped_column(Date)
