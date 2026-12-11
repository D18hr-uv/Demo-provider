"""P2-01/02: products, price facts, claims

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-12 00:13:03.287478
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Must exist before the composite FKs that reference it.
    op.create_unique_constraint(
        "uq_business_profiles_id_tenant", "business_profiles", ["id", "tenant_id"]
    )
    op.create_table(
        "products_services",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), server_default="active", nullable=False),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind IN ('product', 'service')", name=op.f("ck_products_services_kind_valid")
        ),
        sa.CheckConstraint(
            "status IN ('active', 'retired')", name=op.f("ck_products_services_status_valid")
        ),
        sa.ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_products_services_business_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_products_services_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products_services")),
        sa.UniqueConstraint("id", "tenant_id", name="uq_products_services_id_tenant"),
    )
    op.create_index(
        op.f("ix_products_services_business_id"), "products_services", ["business_id"], unique=False
    )
    op.create_index(
        op.f("ix_products_services_tenant_id"), "products_services", ["tenant_id"], unique=False
    )
    op.create_table(
        "claims",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("business_id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=True),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), server_default="draft", nullable=False),
        sa.Column("evidence", sa.Text(), nullable=True),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "kind = 'prohibited' OR evidence IS NOT NULL", name=op.f("ck_claims_evidence_required")
        ),
        sa.CheckConstraint("kind IN ('approved', 'prohibited')", name=op.f("ck_claims_kind_valid")),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'retired')", name=op.f("ck_claims_status_valid")
        ),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from", name=op.f("ck_claims_window_valid")
        ),
        sa.ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_claims_business_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["products_services.id", "products_services.tenant_id"],
            name="fk_claims_product_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_claims_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_claims")),
    )
    op.create_index(op.f("ix_claims_business_id"), "claims", ["business_id"], unique=False)
    op.create_index(op.f("ix_claims_tenant_id"), "claims", ["tenant_id"], unique=False)
    op.create_table(
        "price_facts",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("product_id", sa.UUID(), nullable=False),
        sa.Column("label", sa.Text(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=14, scale=2), nullable=False),
        sa.Column("currency", sa.Text(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("valid_to", sa.Date(), nullable=True),
        sa.Column("id", sa.UUID(), server_default=sa.text("gen_random_uuid()"), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name=op.f("ck_price_facts_currency_iso")),
        sa.CheckConstraint("amount >= 0", name=op.f("ck_price_facts_amount_non_negative")),
        sa.CheckConstraint(
            "valid_to IS NULL OR valid_to >= valid_from", name=op.f("ck_price_facts_window_valid")
        ),
        sa.ForeignKeyConstraint(
            ["product_id", "tenant_id"],
            ["products_services.id", "products_services.tenant_id"],
            name="fk_price_facts_product_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_price_facts_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_price_facts")),
    )
    op.create_index(op.f("ix_price_facts_product_id"), "price_facts", ["product_id"], unique=False)
    op.create_index(op.f("ix_price_facts_tenant_id"), "price_facts", ["tenant_id"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_price_facts_tenant_id"), table_name="price_facts")
    op.drop_index(op.f("ix_price_facts_product_id"), table_name="price_facts")
    op.drop_table("price_facts")
    op.drop_index(op.f("ix_claims_tenant_id"), table_name="claims")
    op.drop_index(op.f("ix_claims_business_id"), table_name="claims")
    op.drop_table("claims")
    op.drop_index(op.f("ix_products_services_tenant_id"), table_name="products_services")
    op.drop_index(op.f("ix_products_services_business_id"), table_name="products_services")
    op.drop_table("products_services")
    op.drop_constraint("uq_business_profiles_id_tenant", "business_profiles", type_="unique")
