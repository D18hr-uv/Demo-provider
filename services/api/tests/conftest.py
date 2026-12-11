import os
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.core.config import Settings

API_DIR = Path(__file__).resolve().parents[1]
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_test",
)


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
