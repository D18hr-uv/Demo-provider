"""Typed, validated application settings (P0-03)."""

import sys
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPO_ROOT / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    app_env: Literal["local", "test"] = "local"
    database_url: str
    log_level: str = "INFO"
    cors_origins: list[str] = ["http://localhost:3000"]
    storage_dir: Path = REPO_ROOT / "storage"
    knowledge_max_bytes: int = 10 * 1024 * 1024
    # P7 local communications: Mailpit SMTP + API, reply addressing, inbound webhook signing.
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    mailpit_api_url: str = "http://localhost:8025"
    mail_from_address: str = "outreach@aisw.local"
    mail_domain: str = "aisw.local"
    reply_domain: str = "replies.aisw.local"
    webhook_secret: str = "local-dev-webhook-secret"
    public_web_url: str = "http://localhost:3000"
    # P9 meeting transport. Local `livekit-server --dev` uses the public dev key/secret below;
    # pointing these at LiveKit Cloud is the only change needed to go remote.
    meeting_provider: str = "livekit"
    livekit_url: str = "ws://127.0.0.1:7880"
    livekit_api_url: str = "http://127.0.0.1:7880"
    livekit_api_key: str = "devkey"
    livekit_api_secret: str = "secret"
    host_step_seconds: int = 40
    voice_enabled: bool = False
    # P10: origins the demo browser may open besides tenant-allowed public domains (synthetic data)
    demo_sandbox_origins: list[str] = ["http://127.0.0.1:8300"]
    browser_action_timeout_ms: int = 10000
    browser_action_dwell_seconds: float = 2.5

    @field_validator("database_url")
    @classmethod
    def _must_be_postgres(cls, value: str) -> str:
        if not value.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError("DATABASE_URL must be a PostgreSQL URL (postgresql+psycopg://...)")
        return value


@lru_cache
def get_settings() -> Settings:
    try:
        return Settings()
    except ValidationError as exc:
        # Report field names and reasons only: input values may contain credentials.
        problems = "; ".join(
            f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        sys.exit(f"Invalid configuration (check .env): {problems}")
