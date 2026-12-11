import uuid
from datetime import datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import IdMixin, TimestampMixin

EMBEDDING_DIMENSIONS = 256
SOURCE_STATUSES = ("processing", "ready", "active", "failed", "deleted")
RIGHTS_BASES = ("owned", "licensed", "customer_provided", "public_permitted")
JOB_STATUSES = ("QUEUED", "RUNNING", "SUCCEEDED", "FAILED")


def _tenant_fk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True
    )


class KnowledgeSource(IdMixin, TimestampMixin, Base):
    """Provenance and processing state of one uploaded source (all versions)."""

    __tablename__ = "knowledge_sources"
    __table_args__ = (
        UniqueConstraint("id", "tenant_id", name="uq_knowledge_sources_id_tenant"),
        ForeignKeyConstraint(
            ["business_id", "tenant_id"],
            ["business_profiles.id", "business_profiles.tenant_id"],
            name="fk_knowledge_sources_business_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint(f"status IN {SOURCE_STATUSES!r}", name="status_valid"),
        CheckConstraint(f"rights_basis IN {RIGHTS_BASES!r}", name="rights_valid"),
        CheckConstraint("file_type IN ('pdf', 'docx', 'txt')", name="file_type_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    business_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    title: Mapped[str] = mapped_column(Text, nullable=False)
    file_type: Mapped[str] = mapped_column(Text, nullable=False)
    original_filename: Mapped[str] = mapped_column(Text, nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    checksum: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    rights_basis: Mapped[str] = mapped_column(Text, nullable=False)
    scan_mode: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="processing")
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")
    approved_version: Mapped[int | None] = mapped_column(Integer)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(Text)
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeJob(IdMixin, TimestampMixin, Base):
    """Durable processing record: one per (source, version) ingest or reprocess."""

    __tablename__ = "knowledge_jobs"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "tenant_id"],
            ["knowledge_sources.id", "knowledge_sources.tenant_id"],
            name="fk_knowledge_jobs_source_tenant",
            ondelete="CASCADE",
        ),
        CheckConstraint(f"status IN {JOB_STATUSES!r}", name="status_valid"),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    file_type: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False, server_default="ingest")
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default="QUEUED", index=True)
    stage: Mapped[str | None] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    error_code: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class KnowledgeChunk(IdMixin, Base):
    """Indexed chunk. Tenant filter is mandatory on every retrieval query."""

    __tablename__ = "knowledge_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "tenant_id"],
            ["knowledge_sources.id", "knowledge_sources.tenant_id"],
            name="fk_knowledge_chunks_source_tenant",
            ondelete="CASCADE",
        ),
        UniqueConstraint("source_id", "source_version", "chunk_no", name="uq_knowledge_chunks_pos"),
        Index("ix_knowledge_chunks_tsv", "tsv", postgresql_using="gin"),
        Index(
            "ix_knowledge_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    tenant_id: Mapped[uuid.UUID] = _tenant_fk()
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, index=True)
    source_version: Mapped[int] = mapped_column(Integer, nullable=False)
    chunk_no: Mapped[int] = mapped_column(Integer, nullable=False)
    page: Mapped[int | None] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    checksum: Mapped[str] = mapped_column(Text, nullable=False)
    embedding: Mapped[list[float]] = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=False)
    embedding_provider: Mapped[str] = mapped_column(Text, nullable=False)
    suspicious: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    tsv: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('english', text)", persisted=True), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
