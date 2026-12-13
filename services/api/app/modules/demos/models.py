"""P8 Demo Studio tables: configs, steps, assets, immutable versions, booking links, sessions,
invites, participants and the append-only session event trace."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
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

DEMO_TYPES = ("software", "api_sandbox", "media", "product_media", "education", "services")
CONFIG_STATUSES = ("draft", "published", "archived")
STEP_KINDS = ("welcome", "discovery", "section", "qa", "closing")
SESSION_MODES = ("booking", "shared")
SESSION_STATUSES = (
    "scheduled",
    "preparing",
    "waiting",
    "live",
    "degraded",
    "completed",
    "cancelled",
    "no_show",
    "failed",
)
TERMINAL_SESSION = ("completed", "cancelled", "no_show", "failed")
ROLES = ("attendee", "observer", "cohost")
ROOM_MODES = ("PLANNED", "LOCAL", "SANDBOX", "LIVE", "SIMULATED")
HOST_STATES = ("none", "claimed", "connected", "fallback", "ended")
CONTROLLERS = ("ai", "human")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


def _updated() -> Mapped[datetime]:
    return mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


def _config_fk(table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["demo_config_id", "tenant_id"],
        ["demo_configs.id", "demo_configs.tenant_id"],
        name=f"fk_{table}_config_tenant",
        ondelete="CASCADE",
    )


def _session_fk(table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["session_id", "tenant_id"],
        ["demo_sessions.id", "demo_sessions.tenant_id"],
        name=f"fk_{table}_session_tenant",
        ondelete="CASCADE",
    )


class DemoConfig(IdMixin, Base):
    """Reusable demo definition (the editable draft). Published versions are DemoVersion rows."""

    __tablename__ = "demo_configs"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_demo_configs_id_tenant"),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_demo_configs_business_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["host_agent_id", "tenant_id"],
            ["agents.id", "agents.tenant_id"],
            name="fk_demo_configs_agent_tenant",
            ondelete="SET NULL (host_agent_id)",
        ),
        CheckConstraint(_in("demo_type", DEMO_TYPES), name="demo_type_valid"),
        CheckConstraint(_in("status", CONFIG_STATUSES), name="status_valid"),
        CheckConstraint("duration_minutes BETWEEN 10 AND 120", name="duration_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    objective: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    audience: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    demo_type: Mapped[str] = mapped_column(Text, nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    locale: Mapped[str] = mapped_column(Text, nullable=False, server_default="en")
    host_agent_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    disclosure_text: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    knowledge_source_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), nullable=False, server_default="{}"
    )
    tools_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    access_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")
    policies_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    fallback_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default="{}"
    )
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="draft")
    current_version: Mapped[int | None] = mapped_column(Integer)
    has_changes: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class DemoStep(IdMixin, Base):
    __tablename__ = "demo_steps"
    __table_args__ = (
        _config_fk("demo_steps"),
        UniqueConstraint("demo_config_id", "sequence", name="uq_demo_steps_sequence"),
        CheckConstraint(_in("kind", STEP_KINDS), name="kind_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    demo_config_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, server_default="{}")


class DemoAsset(IdMixin, Base):
    __tablename__ = "demo_assets"
    __table_args__ = (_config_fk("demo_assets"),)

    tenant_id: Mapped[uuid.UUID] = _tenant()
    demo_config_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    filename: Mapped[str] = mapped_column(Text, nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    media_type: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    checksum: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = _created()


class DemoVersion(IdMixin, Base):
    """Immutable published snapshot (append-only)."""

    __tablename__ = "demo_versions"
    __table_args__ = (
        _config_fk("demo_versions"),
        UniqueConstraint("demo_config_id", "version", name="uq_demo_versions_version"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    demo_config_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    published_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT")
    )
    published_at: Mapped[datetime] = _created()


class BookingLink(IdMixin, Base):
    """Reusable public booking page address. The key is a page address, not a credential."""

    __tablename__ = "booking_links"
    __table_args__ = (_config_fk("booking_links"),)

    tenant_id: Mapped[uuid.UUID] = _tenant()
    demo_config_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    link_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class DemoSession(IdMixin, Base):
    __tablename__ = "demo_sessions"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_demo_sessions_id_tenant"),
        _config_fk("demo_sessions"),
        CheckConstraint(_in("mode", SESSION_MODES), name="mode_valid"),
        CheckConstraint(_in("status", SESSION_STATUSES), name="status_valid"),
        CheckConstraint(_in("provider_mode", ROOM_MODES), name="provider_mode_valid"),
        CheckConstraint(_in("host_state", HOST_STATES), name="host_state_valid"),
        CheckConstraint(_in("controller", CONTROLLERS), name="controller_valid"),
        CheckConstraint("end_at > start_at", name="time_order"),
        CheckConstraint("capacity BETWEEN 1 AND 50", name="capacity_valid"),
        Index("ix_demo_sessions_tenant_start", "tenant_id", "start_at"),
        Index("ix_demo_sessions_status_start", "status", "start_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    demo_config_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    demo_version: Mapped[int] = mapped_column(Integer, nullable=False)
    mode: Mapped[str] = mapped_column(Text, nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="scheduled")
    capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    lobby_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="10")
    late_join_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="10")
    room_ref: Mapped[str | None] = mapped_column(Text)
    provider_mode: Mapped[str] = mapped_column(Text, nullable=False, server_default="PLANNED")
    reminder_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # P9 AI host lease (exactly-once join) and who controls the room.
    host_state: Mapped[str] = mapped_column(Text, nullable=False, server_default="none")
    host_worker_id: Mapped[str | None] = mapped_column(Text)
    host_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    controller: Mapped[str] = mapped_column(Text, nullable=False, server_default="ai")
    controller_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    current_step: Mapped[int] = mapped_column(Integer, nullable=False, server_default="-1")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    end_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class DemoInvite(IdMixin, Base):
    """Scoped join credential. Only the sha256 of the token is stored."""

    __tablename__ = "demo_invites"
    __table_args__ = (
        _session_fk("demo_invites"),
        CheckConstraint(_in("role", ROLES), name="role_valid"),
        CheckConstraint("max_uses >= 1 AND use_count >= 0", name="uses_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    role: Mapped[str] = mapped_column(Text, nullable=False, server_default="attendee")
    label: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    max_uses: Mapped[int] = mapped_column(Integer, nullable=False)
    use_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class DemoParticipant(IdMixin, Base):
    __tablename__ = "demo_participants"
    __table_args__ = (
        _session_fk("demo_participants"),
        CheckConstraint(_in("role", ROLES), name="role_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    invite_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("demo_invites.id", ondelete="SET NULL")
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    email: Mapped[str | None] = mapped_column(Text)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    role: Mapped[str] = mapped_column(Text, nullable=False)
    consent_state: Mapped[str] = mapped_column(Text, nullable=False, server_default="accepted")
    joined_at: Mapped[datetime] = _created()
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DemoEvent(IdMixin, Base):
    """Append-only session trace. data_redacted never holds contact details."""

    __tablename__ = "demo_events"
    __table_args__ = (
        _session_fk("demo_events"),
        Index("ix_demo_events_session_time", "session_id", "occurred_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    seq: Mapped[int] = mapped_column(BigInteger, Identity(), nullable=False, unique=True)
    occurred_at: Mapped[datetime] = _created()
    actor_ref: Mapped[str] = mapped_column(Text, nullable=False, server_default="system")
    data_redacted: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


NOTIFICATION_KINDS = ("confirm", "reminder", "rescheduled", "cancelled")
NOTIFICATION_STATUSES = ("queued", "submitting", "sent", "skipped", "failed")


class DemoNotification(IdMixin, Base):
    """An email about a booked session (sent to Mailpit, LOCAL). The join link inside it is
    minted at send time, so no raw token is ever stored."""

    __tablename__ = "demo_notifications"
    __table_args__ = (
        _session_fk("demo_notifications"),
        CheckConstraint(_in("kind", NOTIFICATION_KINDS), name="kind_valid"),
        CheckConstraint(_in("status", NOTIFICATION_STATUSES), name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    to_address: Mapped[str] = mapped_column(Text, nullable=False)
    to_timezone: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    provider_ref: Mapped[str | None] = mapped_column(Text)
    skip_reason: Mapped[str | None] = mapped_column(Text)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()


class DemoShot(IdMixin, Base):
    """P10-04 a screenshot the AI host took after a browser action. Served only to the session's
    participants and staff; never public."""

    __tablename__ = "demo_shots"
    __table_args__ = (
        _session_fk("demo_shots"),
        Index("ix_demo_shots_session", "session_id", "created_at"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    caption: Mapped[str] = mapped_column(Text, nullable=False)
    page_url: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = _created()


class DemoReport(IdMixin, Base):
    """P10-06 the post-demo report. The generated part never changes once built; a person's
    corrections are kept beside it in edited_json."""

    __tablename__ = "demo_reports"
    __table_args__ = (
        _session_fk("demo_reports"),
        UniqueConstraint("session_id", name="uq_demo_reports_session"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    generated_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    edited_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    edited_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    crm_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    crm_approved_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()
