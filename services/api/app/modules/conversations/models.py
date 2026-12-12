"""P7 communication tables: conversations, messages, send attempts, suppression, webhooks, chat."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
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

CHANNELS = ("email", "webchat", "whatsapp", "sms", "linkedin", "voice")
CONVERSATION_STATUSES = ("open", "replied", "needs_human", "closed")
HANDLING = ("agent", "human")
MESSAGE_STATUSES = (
    "queued",
    "submitting",
    "submitted",
    "delivered",
    "simulated",
    "received",
    "failed",
    "cancelled",
)
SENDER_TYPES = ("human", "agent", "contact", "visitor", "system")
ATTEMPT_STATUSES = ("queued", "submitting", "submitted", "failed", "cancelled")
PROVIDER_MODES = ("LIVE", "SANDBOX", "SIMULATED", "LOCAL")
SUPPRESSION_REASONS = ("opt_out", "objection", "complaint", "bounce", "manual")
SUPPRESSION_SOURCES = ("reply", "api", "chat")
WEBHOOK_STATUSES = ("processed", "duplicate", "unmatched", "rejected")


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(v) for v in values)})"


def _tenant() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Conversation(IdMixin, Base):
    """One thread with a contact (or an anonymous web-chat visitor) on one channel."""

    __tablename__ = "conversations"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_conversations_id_tenant"),
        ForeignKeyConstraint(
            ["lead_id", "tenant_id"],
            ["leads.id", "leads.tenant_id"],
            name="fk_conversations_lead_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["contact_id", "tenant_id"],
            ["contacts.id", "contacts.tenant_id"],
            name="fk_conversations_contact_tenant",
            ondelete="SET NULL (contact_id)",
        ),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_conversations_business_tenant",
            ondelete="SET NULL (business_id)",
        ),
        Index(
            "uq_conversations_lead_channel",
            "tenant_id",
            "lead_id",
            "channel",
            unique=True,
            postgresql_where=text("lead_id IS NOT NULL"),
        ),
        CheckConstraint(_in("channel", CHANNELS), name="channel_valid"),
        CheckConstraint(_in("status", CONVERSATION_STATUSES), name="status_valid"),
        CheckConstraint(_in("handling", HANDLING), name="handling_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    lead_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    business_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="open")
    handling: Mapped[str] = mapped_column(Text, nullable=False, server_default="agent")
    subject: Mapped[str | None] = mapped_column(Text)
    reply_token: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    visitor_token_hash: Mapped[str | None] = mapped_column(Text, unique=True)
    visitor_label: Mapped[str | None] = mapped_column(Text)
    visitor_email: Mapped[str | None] = mapped_column(Text)
    assigned_agent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agents.id", ondelete="SET NULL")
    )
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Message(IdMixin, Base):
    """One inbound or outbound message. Status separates queued / submitted / delivered."""

    __tablename__ = "messages"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_messages_id_tenant"),
        ForeignKeyConstraint(
            ["conversation_id", "tenant_id"],
            ["conversations.id", "conversations.tenant_id"],
            name="fk_messages_conversation_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint("direction IN ('in', 'out')", name="direction_valid"),
        CheckConstraint(_in("sender_type", SENDER_TYPES), name="sender_type_valid"),
        CheckConstraint(_in("status", MESSAGE_STATUSES), name="status_valid"),
        CheckConstraint(_in("provider_mode", PROVIDER_MODES), name="provider_mode_valid"),
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
        Index("ix_messages_provider_ref", "provider_ref"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    conversation_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    direction: Mapped[str] = mapped_column(Text, nullable=False)
    sender_type: Mapped[str] = mapped_column(Text, nullable=False)
    sender_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("agent_runs.id", ondelete="SET NULL")
    )
    subject: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    provider_mode: Mapped[str] = mapped_column(Text, nullable=False)
    provider_ref: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    intent: Mapped[str | None] = mapped_column(Text)
    policy_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = _created()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommunicationAttempt(IdMixin, Base):
    """External side-effect ledger: one per outbound message, retried under one idempotency key."""

    __tablename__ = "communication_attempts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["message_id", "tenant_id"],
            ["messages.id", "messages.tenant_id"],
            name="fk_communication_attempts_message_tenant",
            ondelete="CASCADE",
        ),
        UniqueConstraint("message_id", name="uq_communication_attempts_message"),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_communication_attempts_key"),
        CheckConstraint(_in("status", ATTEMPT_STATUSES), name="status_valid"),
        CheckConstraint(_in("provider_mode", PROVIDER_MODES), name="provider_mode_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    message_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    recipient: Mapped[str] = mapped_column(Text, nullable=False)
    provider_mode: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="queued")
    provider_ref: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(Text)
    tries: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class SuppressionRecord(IdMixin, Base):
    """Append-only opt-out/objection. Stores a hash of the address, never the address itself."""

    __tablename__ = "suppression_records"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "subject_match_key", "channel", name="uq_suppression_key_channel"
        ),
        CheckConstraint(_in("channel", ("all", *CHANNELS)), name="channel_valid"),
        CheckConstraint(_in("reason", SUPPRESSION_REASONS), name="reason_valid"),
        CheckConstraint(_in("source", SUPPRESSION_SOURCES), name="source_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    subject_match_key: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), index=True)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = _created()


class WebhookEvent(IdMixin, Base):
    """Every inbound provider event, deduplicated by (provider, event_id) before any processing."""

    __tablename__ = "webhook_events"
    __table_args__ = (
        UniqueConstraint("provider", "event_id", name="uq_webhook_events_provider_event"),
        CheckConstraint(_in("status", WEBHOOK_STATUSES), name="status_valid"),
    )

    provider: Mapped[str] = mapped_column(Text, nullable=False)
    event_id: Mapped[str] = mapped_column(Text, nullable=False)
    received_at: Mapped[datetime] = _created()
    verified: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    tenant_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    detail_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )


class ChatWidget(IdMixin, Base):
    """A business's public website chat widget (FR-COM-WEBCHAT-001)."""

    __tablename__ = "chat_widgets"
    __table_args__ = (
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_chat_widgets_business_tenant",
            ondelete="CASCADE",
        ),
        UniqueConstraint("business_id", name="uq_chat_widgets_business"),
        UniqueConstraint("widget_key", name="uq_chat_widgets_key"),
        CheckConstraint("retention_days BETWEEN 1 AND 365", name="retention_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant()
    business_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    widget_key: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    retention_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="30")
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
