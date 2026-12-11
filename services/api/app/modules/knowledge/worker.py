"""Resume queued knowledge jobs (e.g. after a crash).

Run: uv run python -m app.modules.knowledge.worker
"""

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.knowledge.jobs import process_job
from app.modules.knowledge.models import KnowledgeJob
from app.modules.knowledge.storage import ObjectStore


def run_pending(engine: Engine, store: ObjectStore, limit: int = 100) -> int:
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
