import uuid
from typing import Any

from sqlalchemy import CheckConstraint, ForeignKey, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin, TimestampMixin

ROLES = ("owner", "admin", "sales_manager", "sales_member", "approver", "analyst")


class Tenant(IdMixin, TimestampMixin, Base):
    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
    region_code: Mapped[str] = mapped_column(Text, nullable=False, server_default="IN")
    default_timezone: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="Asia/Kolkata"
    )
    locale: Mapped[str] = mapped_column(Text, nullable=False, server_default="en-IN")
    jurisdiction: Mapped[str] = mapped_column(Text, nullable=False, server_default="IN")
    # P11: "synthetic_seed" for workspaces the demo seed made, so metrics are labelled as such.
    data_origin: Mapped[str] = mapped_column(Text, nullable=False, server_default="user")

    __table_args__ = (
        CheckConstraint("data_origin IN ('user', 'synthetic_seed')", name="data_origin_valid"),
    )


class Membership(IdMixin, TimestampMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_memberships_tenant_user"),
        CheckConstraint(f"role IN {ROLES!r}", name="role_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")


class Workspace(IdMixin, TimestampMixin, Base):
    __tablename__ = "workspaces"
    __table_args__ = (UniqueConstraint("id", "tenant_id", name="uq_workspaces_id_tenant"),)

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    settings_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="active")
