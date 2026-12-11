"""Resume queued knowledge jobs (e.g. after a crash).

Run: uv run python -m app.modules.knowledge.worker
"""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.modules.knowledge.jobs import process_job
from app.modules.knowledge.models import KnowledgeJob
from app.modules.knowledge.storage import ObjectStore

STALE_AFTER = timedelta(minutes=10)
MAX_ATTEMPTS = 3


def requeue_stale(engine: Engine, now: datetime | None = None) -> None:
    """Jobs left RUNNING by a crash or restart go back to the queue (or fail after 3 tries)."""
    cutoff = (now or datetime.now(UTC)) - STALE_AFTER
    stale = (KnowledgeJob.status == "RUNNING") & (KnowledgeJob.started_at < cutoff)
    with Session(engine) as db, db.begin():
        db.execute(
            update(KnowledgeJob)
            .where(stale, KnowledgeJob.attempts >= MAX_ATTEMPTS)
            .values(status="FAILED", error_code="TOO_MANY_ATTEMPTS", finished_at=datetime.now(UTC))
        )
        db.execute(
            update(KnowledgeJob)
            .where(stale, KnowledgeJob.attempts < MAX_ATTEMPTS)
            .values(status="QUEUED")
        )


def run_pending(engine: Engine, store: ObjectStore, limit: int = 100) -> int:
    requeue_stale(engine)
    with Session(engine) as db:
        ids = list(
            db.scalars(
                select(KnowledgeJob.id)
                .where(KnowledgeJob.status == "QUEUED")
                .order_by(KnowledgeJob.created_at)
                .limit(limit)
            )
        )
    for job_id in ids:
        process_job(engine, store, job_id)
    return len(ids)


def main() -> None:
    from app.core.config import get_settings
    from app.db.session import get_engine

    settings = get_settings()
    engine = get_engine(settings)
    count = run_pending(engine, ObjectStore(settings.storage_dir))
    engine.dispose()
    print(f"knowledge worker: processed {count} queued job(s)")


if __name__ == "__main__":
    main()
