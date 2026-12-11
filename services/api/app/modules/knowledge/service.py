"""Knowledge source use cases (FR-KNOW-001/009)."""

import uuid

from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.businesses import repository as business_repository
from app.modules.knowledge import repository
from app.modules.knowledge.models import KnowledgeJob, KnowledgeSource
from app.modules.knowledge.schemas import JobOut, SourceForm, SourceOut
from app.modules.knowledge.storage import ObjectStore
from app.modules.knowledge.validation import (
    SCAN_MODE,
    FileType,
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
