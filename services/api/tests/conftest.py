import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, create_engine, text

from app.core.config import Settings

pytest_plugins = ["tests.meeting_helpers"]

API_DIR = Path(__file__).resolve().parents[1]
TEST_DB_URL = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_test",
)

# Every application table except system_metadata, children first.
APP_TABLES = [
    "demo_reports",
    "follow_up_tasks",
    "demo_shots",
    "usage_events",
    "demo_notifications",
    "demo_events",
    "demo_participants",
    "demo_invites",
    "bookings",
    "demo_sessions",
    "booking_links",
    "demo_versions",
    "demo_assets",
    "demo_steps",
    "demo_configs",
    "availability_schedules",
    "webhook_events",
    "suppression_records",
    "communication_attempts",
    "messages",
    "conversations",
    "chat_widgets",
    "emergency_stops",
    "approval_requests",
    "simulated_outbox",
    "tool_executions",
    "tasks",
    "agent_run_steps",
    "agent_runs",
    "score_overrides",
    "lead_scores",
    "icp_profiles",
    "research_items",
    "research_runs",
    "lead_import_rows",
    "lead_imports",
    "activities",
    "leads",
    "pipeline_stages",
    "lead_sources",
    "contacts",
    "companies",
    "knowledge_chunks",
    "knowledge_jobs",
    "knowledge_sources",
    "policy_decisions",
    "agent_tool_grants",
    "agent_versions",
    "agents",
    "claims",
    "price_facts",
    "products_services",
    "business_profiles",
    "workspaces",
    "memberships",
    "sessions",
    "tenants",
    "users",
]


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


@pytest.fixture
def api(test_settings: Settings, clean_db: Engine, tmp_path: Path):  # type: ignore[no-untyped-def]
    """TestClient factory on a clean database. Each call returns a client with its own cookies.

    Each test gets its own object-storage directory under tmp_path.
    """
    from fastapi.testclient import TestClient

    from app.main import create_app

    app = create_app(test_settings.model_copy(update={"storage_dir": tmp_path / "storage"}))

    def make() -> TestClient:
        return TestClient(app, raise_server_exceptions=False)

    return make


def register(client, email: str = "owner@example.test", password: str = "correct-horse-1"):  # type: ignore[no-untyped-def]
    r = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Owner"},
    )
    assert r.status_code == 201, r.text
    return r.json()["data"]["user"]


def create_tenant(client, name: str = "Acme", **extra):  # type: ignore[no-untyped-def]
    r = client.post("/api/v1/tenants", json={"name": name, **extra})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def add_member(engine: Engine, tenant_id: str, user_id: str, role: str) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("INSERT INTO memberships (tenant_id, user_id, role) VALUES (:t, :u, :r)"),
            {"t": tenant_id, "u": user_id, "r": role},
        )


def upload(client, headers, content: bytes, filename: str = "doc.txt", **fields):  # type: ignore[no-untyped-def]
    data = {"title": "Doc", "rights_basis": "owned", **fields}
    return client.post(
        "/api/v1/knowledge/sources",
        headers=headers,
        files={"file": (filename, content, "application/octet-stream")},
        data=data,
    )


def upload_csv(client, headers, content: bytes | str, filename: str = "leads.csv", **fields):  # type: ignore[no-untyped-def]
    if isinstance(content, str):
        content = content.encode()
    return client.post(
        "/api/v1/leads/imports",
        headers=headers,
        files={"file": (filename, content, "text/csv")},
        data=fields,
    )
