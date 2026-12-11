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
    func,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin, TimestampMixin

AGENT_ROLES = (
    "research",
    "qualification",
    "sales_strategy",
    "outreach",
    "conversation",
    "scheduling",
    "demo_host",
    "follow_up",
    "crm_assistant",
    "generalist",
)
AUTONOMY_PRESETS = ("assistant", "supervised", "autonomous", "advanced")
AGENT_STATUSES = ("draft", "active", "paused")


class Agent(IdMixin, TimestampMixin, Base):
    __tablename__ = "agents"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_agents_id_tenant"),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_agents_business_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint(f"role IN {AGENT_ROLES!r}", name="role_valid"),
        CheckConstraint(f"autonomy_preset IN {AUTONOMY_PRESETS!r}", name="preset_valid"),
        CheckConstraint(f"status IN {AGENT_STATUSES!r}", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    business_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    name: Mapped[str] = mapped_column(Text, nullable=False)
    role: Mapped[str] = mapped_column(Text, nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[str] = mapped_column(Text, nullable=False, server_default="en")
    tone: Mapped[str | None] = mapped_column(Text)
    disclosure: Mapped[str] = mapped_column(Text, nullable=False)
    autonomy_preset: Mapped[str] = mapped_column(Text, nullable=False, server_default="assistant")
    knowledge_scope: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default="[]")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False, server_default="v1")
    current_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class AgentVersion(IdMixin, Base):
    """Immutable snapshot of an agent's full configuration (FR-AGENT-004)."""

    __tablename__ = "agent_versions"
    __table_args__ = (
        UniqueConstraint("agent_id", "version", name="uq_agent_versions_agent_version"),
        ForeignKeyConstraint(
            ["agent_id", "tenant_id"],
            ["agents.id", "agents.tenant_id"],
            name="fk_agent_versions_agent_tenant",
            ondelete="CASCADE",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    config: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AgentToolGrant(IdMixin, TimestampMixin, Base):
    """Least-privilege grant of one manifest tool to one agent (P2-04)."""

    __tablename__ = "agent_tool_grants"
    __table_args__ = (
        UniqueConstraint("agent_id", "tool_name", name="uq_agent_tool_grants_agent_tool"),
        ForeignKeyConstraint(
            ["agent_id", "tenant_id"],
            ["agents.id", "agents.tenant_id"],
            name="fk_agent_tool_grants_agent_tenant",
            ondelete="CASCADE",
        ),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    agent_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    tool_name: Mapped[str] = mapped_column(Text, nullable=False)
    scopes: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False)
    limits_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    granted_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
