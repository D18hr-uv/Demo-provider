"""P11-05 clean reset/seed: seeding twice changes nothing, and reset + seed always lands on the
same data, so every investor run starts from the same place."""

from pathlib import Path

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.modules.knowledge.storage import ObjectStore
from app.seeds import demo
from tests.conftest import APP_TABLES


def _seed(engine: Engine, storage: Path) -> None:
    with Session(engine) as db, db.begin():
        demo.seed_demo(db)
    demo.seed_knowledge(engine, ObjectStore(storage))
    demo.seed_leads(engine)
    demo.seed_qualification(engine)
    demo.seed_runs(engine)
    demo.seed_chat_widgets(engine)
    demo.seed_demos(engine)


def _counts(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        tables = conn.execute(
            text(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public' "
                "AND tablename <> 'alembic_version' ORDER BY tablename"
            )  # fmt: skip
        ).scalars()
        return {t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one() for t in tables}


def _truncate(engine: Engine) -> None:
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(APP_TABLES)} CASCADE"))


def test_seed_twice_and_reset_seed_give_the_same_data(clean_db: Engine, tmp_path: Path) -> None:
    _seed(clean_db, tmp_path / "a")
    first = _counts(clean_db)
    assert first["tenants"] == 2 and first["leads"] > 0 and first["demo_configs"] > 0
    _seed(clean_db, tmp_path / "a")
    assert _counts(clean_db) == first  # idempotent: nothing doubled
    _truncate(clean_db)
    _seed(clean_db, tmp_path / "b")
    assert _counts(clean_db) == first  # a reset lands on the same data
