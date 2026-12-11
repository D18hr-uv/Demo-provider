"""P3-03: durable processing job. Each stage is persisted; failures carry a reason code."""

import hashlib
import uuid
from datetime import UTC, datetime

import structlog
from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from app.modules.knowledge.chunking import chunk_pages
from app.modules.knowledge.embeddings import EmbeddingProvider, HashingEmbedder
from app.modules.knowledge.extraction import ExtractionError, extract
from app.modules.knowledge.injection import is_suspicious
from app.modules.knowledge.models import KnowledgeChunk, KnowledgeJob, KnowledgeSource
from app.modules.knowledge.storage import ObjectStore

_log = structlog.get_logger("knowledge.jobs")


def _now() -> datetime:
    return datetime.now(UTC)


def _claim(engine: Engine, job_id: uuid.UUID) -> KnowledgeJob | None:
    """Atomically move QUEUED → RUNNING. Returns None if another worker has it or it is done."""
    with Session(engine, expire_on_commit=False) as db, db.begin():
        job = db.scalar(
            select(KnowledgeJob)
            .where(KnowledgeJob.id == job_id, KnowledgeJob.status == "QUEUED")
            .with_for_update(skip_locked=True)
        )
        if job is None:
            return None
        job.status, job.stage, job.started_at = "RUNNING", "extract", _now()
        job.attempts += 1
        return job


def _stage(engine: Engine, job_id: uuid.UUID, stage: str) -> None:
    with Session(engine) as db, db.begin():
        job = db.get(KnowledgeJob, job_id)
        if job is not None:
            job.stage = stage


def _fail(engine: Engine, job: KnowledgeJob, code: str) -> None:
    with Session(engine) as db, db.begin():
        row = db.get(KnowledgeJob, job.id, with_for_update=True)
        if row is None:
            return
        row.status, row.error_code, row.finished_at = "FAILED", code, _now()
        source = db.get(KnowledgeSource, job.source_id, with_for_update=True)
        if (
            source is not None
            and source.status != "deleted"
            and source.version == job.source_version
        ):
            source.status, source.error_code = "failed", code
    _log.warning("knowledge.job_failed", job_id=str(job.id), error_code=code)


def process_job(
    engine: Engine,
    store: ObjectStore,
    job_id: uuid.UUID,
    embedder: EmbeddingProvider | None = None,
) -> None:
    """Every claimed job ends SUCCEEDED or FAILED with a reason code — never stuck RUNNING."""
    job = _claim(engine, job_id)
    if job is None:
        return
    try:
        _run(engine, store, job, embedder or HashingEmbedder())
    except Exception:  # noqa: BLE001 - any unexpected failure must still end the job
        _log.exception("knowledge.job_crashed", job_id=str(job.id))
        _fail(engine, job, "PROCESSING_FAILED")


def _run(
    engine: Engine, store: ObjectStore, job: KnowledgeJob, embedder: EmbeddingProvider
) -> None:
    try:
        pages = extract(store.path(job.object_key), job.file_type)
    except ExtractionError as exc:
        _fail(engine, job, exc.code)
        return
    except FileNotFoundError:
        _fail(engine, job, "OBJECT_MISSING")
        return
    _stage(engine, job.id, "chunk")
    # PostgreSQL text cannot hold NUL; some PDFs yield it.
    pages = [(page, text.replace("\x00", "")) for page, text in pages]
    chunks = chunk_pages(pages)
    if not chunks:
        _fail(engine, job, "NO_TEXT_EXTRACTED")
        return
    _stage(engine, job.id, "embed")
    vectors = embedder.embed([c.text for c in chunks])

    with Session(engine) as db, db.begin():
        row = db.get(KnowledgeJob, job.id, with_for_update=True)
        source = db.get(KnowledgeSource, job.source_id, with_for_update=True)
        if row is None:
            return
        if source is None or source.status == "deleted" or source.version != job.source_version:
            row.status, row.error_code, row.finished_at = "FAILED", "SOURCE_CHANGED", _now()
            return
        row.stage = "index"
        # Replace this version's chunks (reprocess) and drop older versions' chunks: once a new
        # version is indexed, stale content must not be retrievable (FR-KNOW-009).
        db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.source_id == source.id))
        for chunk, vector in zip(chunks, vectors, strict=True):
            db.add(
                KnowledgeChunk(
                    tenant_id=source.tenant_id,
                    source_id=source.id,
                    source_version=job.source_version,
                    chunk_no=chunk.chunk_no,
                    page=chunk.page,
                    text=chunk.text,
                    checksum=hashlib.sha256(chunk.text.encode()).hexdigest(),
                    embedding=vector,
                    embedding_provider=embedder.name,
                    suspicious=is_suspicious(chunk.text),
                )
            )
        source.chunk_count = len(chunks)
        source.processed_at = _now()
        source.error_code = None
        source.status = "active" if source.approved_version == source.version else "ready"
        row.status, row.finished_at = "SUCCEEDED", _now()
    _log.info("knowledge.job_succeeded", job_id=str(job.id), chunks=len(chunks))
