"""P0-06: liveness and readiness; P0-05: baseline migration."""

import time

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import Settings
from app.main import create_app


def test_health_ok(test_settings: Settings) -> None:
    r = TestClient(create_app(test_settings)).get("/health")
    assert r.status_code == 200
    assert r.json()["data"] == {"status": "ok"}


def test_ready_ok_with_database(test_settings: Settings, migrated_db: str) -> None:
    r = TestClient(create_app(test_settings)).get("/ready")
    assert r.status_code == 200
    assert r.json()["data"] == {"status": "ready", "checks": {"database": "ok"}}


def test_ready_503_when_database_down() -> None:
    down = Settings(
        app_env="test",
        database_url="postgresql+psycopg://aisw:x@localhost:1/aisw_test",
        _env_file=None,
    )
    started = time.monotonic()
    r = TestClient(create_app(down)).get("/ready")
    assert time.monotonic() - started < 5
    assert r.status_code == 503
    body = r.json()
    assert body["error"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert body["error"]["details"] == [{"code": "DATABASE_UNAVAILABLE"}]
    assert "localhost:1" not in r.text


def test_baseline_migration_row(migrated_db: str) -> None:
    engine = create_engine(migrated_db)
    with engine.connect() as conn:
        value = conn.execute(
            text("SELECT value FROM system_metadata WHERE key = 'schema_baseline'")
        ).scalar_one()
    engine.dispose()
    assert value == "P0"
