import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

from app.core.config import Settings

API_DIR = Path(__file__).resolve().parents[1]
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_test",
)

# Every application table except system_metadata, children first.
APP_TABLES = ["business_profiles", "workspaces", "memberships", "sessions", "tenants", "users"]


@pytest.fixture(scope="session")
def test_settings() -> Settings:
    return Settings(app_env="test", database_url=TEST_DB_URL, _env_file=None)


@pytest.fixture(scope="session")
def migrated_db(test_settings: Settings) -> str:
    cfg = Config(str(API_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(API_DIR / "migrations"))
    cfg.attributes["database_url"] = test_settings.database_url
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    return test_settings.database_url


@pytest.fixture(scope="session")
def db_engine(migrated_db: str) -> Iterator[Engine]:
    engine = create_engine(migrated_db)
    yield engine
    engine.dispose()


@pytest.fixture
def clean_db(db_engine: Engine) -> Iterator[Engine]:
    """Gives a migrated, empty database; truncates app tables afterwards."""
    yield db_engine
    with db_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {', '.join(APP_TABLES)} CASCADE"))
