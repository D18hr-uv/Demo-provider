"""P8 scheduling tables: per-tenant availability and bookings (one booking per demo session)."""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    ARRAY,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin

DEFAULT_WEEK: dict[str, list[list[str]]] = {
    d: [["09:00", "17:00"]] for d in ("mon", "tue", "wed", "thu", "fri")
}


class AvailabilitySchedule(IdMixin, Base):
    """When demos can be booked. All times are interpreted in ``timezone``; storage is UTC."""

    __tablename__ = "availability_schedules"
    __table_args__ = (
        CheckConstraint("buffer_minutes BETWEEN 0 AND 120", name="buffer_valid"),
        CheckConstraint("min_notice_minutes BETWEEN 0 AND 10080", name="notice_valid"),
        CheckConstraint("booking_window_days BETWEEN 1 AND 90", name="window_valid"),
        CheckConstraint("max_concurrent BETWEEN 1 AND 20", name="concurrency_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    timezone: Mapped[str] = mapped_column(Text, nullable=False)
    weekly_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    holidays: Mapped[list[date]] = mapped_column(ARRAY(Date), nullable=False, server_default="{}")
    buffer_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="10")
    min_notice_minutes: Mapped[int] = mapped_column(Integer, nullable=False, server_default="240")
    booking_window_days: Mapped[int] = mapped_column(Integer, nullable=False, server_default="30")
    max_concurrent: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class Booking(IdMixin, Base):
    """A visitor's booking through a booking link. Owns exactly one demo session."""

    __tablename__ = "bookings"
    __table_args__ = (
        ForeignKeyConstraint(
            ["session_id", "tenant_id"],
            ["demo_sessions.id", "demo_sessions.tenant_id"],
            name="fk_bookings_session_tenant",
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["contact_id", "tenant_id"],
            ["contacts.id", "contacts.tenant_id"],
            name="fk_bookings_contact_tenant",
            ondelete="SET NULL (contact_id)",
        ),
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_bookings_idempotency"),
        CheckConstraint("status IN ('confirmed', 'cancelled')", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True)
    booking_link_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("booking_links.id", ondelete="SET NULL")
    )
    contact_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    attendee_name: Mapped[str] = mapped_column(Text, nullable=False)
    attendee_email: Mapped[str] = mapped_column(Text, nullable=False)
    attendee_timezone: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    request_hash: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="confirmed")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
