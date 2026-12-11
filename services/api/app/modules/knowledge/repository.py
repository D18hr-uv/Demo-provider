"""Every query is scoped by tenant_id."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.knowledge.models import KnowledgeJob, KnowledgeSource


def get_source(
    db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID, *, for_update: bool = False
) -> KnowledgeSource | None:
    q = select(KnowledgeSource).where(
        KnowledgeSource.tenant_id == tenant_id, KnowledgeSource.id == source_id
    )
    if for_update:
        q = q.with_for_update()
    return db.scalar(q)


def list_sources(db: Session, tenant_id: uuid.UUID) -> list[KnowledgeSource]:
    return list(
        db.scalars(
            select(KnowledgeSource)
            .where(KnowledgeSource.tenant_id == tenant_id)
            .order_by(KnowledgeSource.created_at.desc(), KnowledgeSource.id)
        )
    )


def latest_job(db: Session, tenant_id: uuid.UUID, source_id: uuid.UUID) -> KnowledgeJob | None:
    return db.scalar(
        select(KnowledgeJob)
        .where(KnowledgeJob.tenant_id == tenant_id, KnowledgeJob.source_id == source_id)
        .order_by(KnowledgeJob.created_at.desc(), KnowledgeJob.id.desc())
        .limit(1)
    )


def get_job(db: Session, tenant_id: uuid.UUID, job_id: uuid.UUID) -> KnowledgeJob | None:
    return db.scalar(
        select(KnowledgeJob).where(KnowledgeJob.tenant_id == tenant_id, KnowledgeJob.id == job_id)
    )
