"""p11 tenant data origin

Revision ID: 0026
Revises: 0025
Create Date: 2026-12-14 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0026"
down_revision: str | None = "0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "tenants", sa.Column("data_origin", sa.Text(), server_default="user", nullable=False)
    )
    op.create_check_constraint(
        op.f("ck_tenants_data_origin_valid"),
        "tenants",
        "data_origin IN ('user', 'synthetic_seed')",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_tenants_data_origin_valid"), "tenants", type_="check")
    op.drop_column("tenants", "data_origin")
