"""P2-04: agent tool grants

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12 00:16:48.316492
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agent_tool_grants",
        sa.Column("tenant_id", sa.UUID(), nullable=False),
        sa.Column("agent_id", sa.UUID(), nullable=False),
        sa.Column("tool_name", sa.Text(), nullable=False),
        sa.Column("scopes", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column(
            "limits_json",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default="{}",
            nullable=False,
        ),
        sa.Column("granted_by_user_id", sa.UUID(), nullable=True),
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
        sa.ForeignKeyConstraint(
            ["agent_id", "tenant_id"],
            ["agents.id", "agents.tenant_id"],
            name="fk_agent_tool_grants_agent_tenant",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["granted_by_user_id"],
            ["users.id"],
            name=op.f("fk_agent_tool_grants_granted_by_user_id_users"),
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_agent_tool_grants_tenant_id_tenants"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_agent_tool_grants")),
        sa.UniqueConstraint("agent_id", "tool_name", name="uq_agent_tool_grants_agent_tool"),
    )
    op.create_index(
        op.f("ix_agent_tool_grants_agent_id"), "agent_tool_grants", ["agent_id"], unique=False
    )
    op.create_index(
        op.f("ix_agent_tool_grants_tenant_id"), "agent_tool_grants", ["tenant_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_agent_tool_grants_tenant_id"), table_name="agent_tool_grants")
    op.drop_index(op.f("ix_agent_tool_grants_agent_id"), table_name="agent_tool_grants")
    op.drop_table("agent_tool_grants")
