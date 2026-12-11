"""Knowledge source use cases (FR-KNOW-001/009)."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.businesses import repository as business_repository
from app.modules.knowledge import repository, retrieval
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeJob, KnowledgeSource
from app.modules.knowledge.retrieval import SearchResult
from app.modules.knowledge.schemas import ChunkOut, JobOut, SearchIn, SourceForm, SourceOut
from app.modules.knowledge.storage import ObjectStore
from app.modules.knowledge.validation import (
    MAX_DOCX_UNCOMPRESSED,
    SCAN_MODE,
    FileType,
    docx_uncompressed_size,
    has_malware_signature,
    sanitize_filename,
    sniff_type,
)


def validate_upload(data: bytes, max_bytes: int) -> FileType:
    if len(data) > max_bytes:
        raise AppError(
            "FILE_TOO_LARGE", f"Files may be at most {max_bytes // (1024 * 1024)} MB.", 413
        )
    if not data:
        raise AppError("EMPTY_FILE", "The file is empty.", 422)
    file_type = sniff_type(data)
    if file_type is None:
        raise AppError(
            "UNSUPPORTED_FILE_TYPE", "Upload a PDF, Word (.docx), text or Markdown file.", 422
        )
    if file_type == "docx" and docx_uncompressed_size(data) > MAX_DOCX_UNCOMPRESSED:
        raise AppError(
            "ARCHIVE_TOO_LARGE", "This Word file expands to more than 100 MB of content.", 422
        )
    if has_malware_signature(data):
        raise AppError("MALWARE_DETECTED", "The file was rejected by the malware check.", 422)
    return file_type


def to_out(db: Session, source: KnowledgeSource) -> SourceOut:
    job = repository.latest_job(db, source.tenant_id, source.id)
    return SourceOut(
        id=source.id,
        business_id=source.business_id,
        title=source.title,
        file_type=source.file_type,
        original_filename=source.original_filename,
        checksum=source.checksum,
        size_bytes=source.size_bytes,
        rights_basis=source.rights_basis,
        scan_mode=source.scan_mode,
        status=source.status,
        version=source.version,
        approved_version=source.approved_version,
        approved_at=source.approved_at,
        expires_at=source.expires_at,
        processed_at=source.processed_at,
        error_code=source.error_code,
        chunk_count=source.chunk_count,
        created_at=source.created_at,
        job=JobOut.model_validate(job) if job else None,
    )


def _queue_job(db: Session, source: KnowledgeSource, kind: str) -> KnowledgeJob:
    job = KnowledgeJob(
        tenant_id=source.tenant_id,
        source_id=source.id,
        source_version=source.version,
        object_key=source.object_key,
        file_type=source.file_type,
        kind=kind,
        status="QUEUED",
        attempts=0,
    )
    db.add(job)
    db.flush()
    return job


def create_source(
    db: Session,
    store: ObjectStore,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    form: SourceForm,
    filename: str,
    data: bytes,
    max_bytes: int,
) -> tuple[SourceOut, uuid.UUID]:
    file_type = validate_upload(data, max_bytes)
    if form.business_id is not None and (
        business_repository.get_for_tenant(db, tenant_id, form.business_id) is None
    ):
        raise not_found()
    key, sha = store.put(tenant_id, data)
    source = KnowledgeSource(
        tenant_id=tenant_id,
        business_id=form.business_id,
        title=form.title,
        file_type=file_type,
        original_filename=sanitize_filename(filename),
        object_key=key,
        checksum=sha,
        size_bytes=len(data),
        rights_basis=form.rights_basis,
        scan_mode=SCAN_MODE,
        status="processing",
        version=1,
        chunk_count=0,
        expires_at=form.expires_at,
        created_by_user_id=user_id,
    )
    db.add(source)
    db.flush()
    job = _queue_job(db, source, "ingest")
    db.refresh(source)
    return to_out(db, source), job.id


def require_source(
    db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID, *, for_update: bool = False
) -> KnowledgeSource:
    source = repository.get_source(db, tenant_id, source_id, for_update=for_update)
    if source is None:
        raise not_found()
    return source


def get_source(db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID) -> SourceOut:
    return to_out(db, require_source(db, tenant_id, source_id))


def list_sources(db: Session, tenant_id: uuid.UUID) -> list[SourceOut]:
    return [to_out(db, s) for s in repository.list_sources(db, tenant_id)]


def approve_source(
    db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID, user_id: uuid.UUID
) -> SourceOut:
    source = require_source(db, tenant_id, source_id, for_update=True)
    if source.status == "deleted":
        raise AppError("SOURCE_DELETED", "This source has been deleted.", 409)
    if source.status not in {"ready", "active"}:
        raise AppError(
            "SOURCE_NOT_READY", "Only a successfully processed source can be approved.", 409
        )
    source.approved_version = source.version
    source.approved_at = datetime.now(UTC)
    source.approved_by_user_id = user_id
    source.status = "active"
    db.flush()
    return to_out(db, source)


def list_chunks(db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID) -> list[ChunkOut]:
    source = require_source(db, tenant_id, source_id)
    rows = db.scalars(
        select(KnowledgeChunk)
        .where(KnowledgeChunk.tenant_id == tenant_id, KnowledgeChunk.source_id == source.id)
        .order_by(KnowledgeChunk.source_version.desc(), KnowledgeChunk.chunk_no)
        .limit(200)
    )
    return [ChunkOut.model_validate(c) for c in rows]


def get_job(db: Session, tenant_id: uuid.UUID, job_id: uuid.UUID) -> JobOut:
    job = repository.get_job(db, tenant_id, job_id)
    if job is None:
        raise not_found()
    return JobOut.model_validate(job)


def search(db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, data: SearchIn) -> SearchResult:
    """Human or agent-scoped search. Agent use is policy-gated and recorded (FR-GOV-001)."""
    from app.modules.agents.service import require_agent
    from app.modules.governance.schemas import EvaluateIn
    from app.modules.governance.service import evaluate_action

    business_ids: list[uuid.UUID] | None = None
    source_ids: list[uuid.UUID] | None = None
    if data.business_id is not None:
        if business_repository.get_for_tenant(db, tenant_id, data.business_id) is None:
            raise not_found()
        business_ids = [data.business_id]
    if data.agent_id is not None:
        agent = require_agent(db, tenant_id, data.agent_id)
        decision = evaluate_action(
            db, tenant_id, user_id, EvaluateIn(agent_id=agent.id, tool_name="knowledge.search")
        )
        if decision.outcome != "ALLOW":
            db.commit()  # the denial is part of the audit trail; keep it although we refuse
            raise AppError(
                "POLICY_DENIED",
                "This agent is not allowed to search knowledge.",
                403,
                [{"code": c, "field": "agent_id", "message": c} for c in decision.reason_codes],
            )
        agent_business_ids, source_ids = _agent_scope(agent)
        if agent_business_ids is not None:
            business_ids = agent_business_ids
    if business_ids is None:
        business_ids_for_facts = [b.id for b in business_repository.list_for_tenant(db, tenant_id)]
    else:
        business_ids_for_facts = business_ids
    return retrieval.search(
        db,
        tenant_id,
        data.query,
        business_ids=business_ids,
        source_ids=source_ids,
        fact_business_ids=business_ids_for_facts,
    )


def _agent_scope(agent: Any) -> tuple[list[uuid.UUID] | None, list[uuid.UUID] | None]:
    business_ids = [agent.business_id] if agent.business_id is not None else None
    source_ids = None
    if agent.knowledge_scope:
        # Only source IDs restrict; other entries match nothing (least privilege, no 500).
        source_ids = [sid for s in agent.knowledge_scope if (sid := _as_uuid(s)) is not None]
    return business_ids, source_ids


def search_as_agent(db: Session, tenant_id: uuid.UUID, agent: Any, query: str) -> SearchResult:
    """Agent-scoped search for the runner, which has already recorded the policy decision."""
    business_ids, source_ids = _agent_scope(agent)
    fact_ids = business_ids or [b.id for b in business_repository.list_for_tenant(db, tenant_id)]
    return retrieval.search(
        db,
        tenant_id,
        query,
        business_ids=business_ids,
        source_ids=source_ids,
        fact_business_ids=fact_ids,
    )


def _require_live(db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID) -> KnowledgeSource:
    source = require_source(db, tenant_id, source_id, for_update=True)
    if source.status == "deleted":
        raise AppError("SOURCE_DELETED", "This source has been deleted.", 409)
    return source


def new_version(
    db: Session,
    store: ObjectStore,
    tenant_id: uuid.UUID,
    source_id: uuid.UUID,
    filename: str,
    data: bytes,
    max_bytes: int,
) -> tuple[SourceOut, uuid.UUID]:
    """Upload a replacement file. The approved version keeps serving until this one is indexed;
    once indexed, the old content is removed and the new version needs approval."""
    source = _require_live(db, tenant_id, source_id)
    file_type = validate_upload(data, max_bytes)
    key, sha = store.put(tenant_id, data)
    source.version += 1
    source.file_type = file_type
    source.object_key, source.checksum, source.size_bytes = key, sha, len(data)
    source.original_filename = sanitize_filename(filename)
    source.status, source.error_code = "processing", None
    db.flush()
    job = _queue_job(db, source, "ingest")
    db.refresh(source)
    return to_out(db, source), job.id


def reprocess(
    db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID
) -> tuple[SourceOut, uuid.UUID]:
    source = _require_live(db, tenant_id, source_id)
    source.status, source.error_code = "processing", None
    db.flush()
    job = _queue_job(db, source, "reprocess")
    db.refresh(source)
    return to_out(db, source), job.id


def delete_source(
    db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID
) -> tuple[SourceOut, list[str]]:
    """Tombstone the source, delete every derived chunk, cancel pending jobs, and return the
    object keys no live source still needs (removed after commit). Idempotent."""
    source = require_source(db, tenant_id, source_id, for_update=True)
    if source.status == "deleted":
        return to_out(db, source), []
    source.status, source.deleted_at = "deleted", datetime.now(UTC)
    db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source.id))
    source.chunk_count = 0
    jobs = list(
        db.scalars(
            select(KnowledgeJob).where(
                KnowledgeJob.tenant_id == tenant_id, KnowledgeJob.source_id == source.id
            )
        )
    )
    for job in jobs:
        if job.status == "QUEUED":
            job.status, job.error_code, job.finished_at = (
                "FAILED",
                "SOURCE_DELETED",
                datetime.now(UTC),
            )
    keys = {source.object_key, *(j.object_key for j in jobs)}
    still_used = set(
        db.scalars(
            select(KnowledgeSource.object_key).where(
                KnowledgeSource.tenant_id == tenant_id,
                KnowledgeSource.status != "deleted",
                KnowledgeSource.object_key.in_(keys),
            )
        )
    )
    db.flush()
    return to_out(db, source), sorted(keys - still_used)


def _as_uuid(value: object) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None
