"""P0-03: settings are validated at startup."""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

LOCAL_URL = "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_dev"


def test_accepts_local_defaults() -> None:
    s = Settings(app_env="local", database_url=LOCAL_URL, _env_file=None)
    assert s.app_env == "local"
    assert s.database_url == LOCAL_URL
    assert s.log_level == "INFO"


def test_rejects_unknown_app_env() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="prod", database_url=LOCAL_URL, _env_file=None)


def test_rejects_non_postgres_url() -> None:
    with pytest.raises(ValidationError):
        Settings(app_env="local", database_url="sqlite:///x.db", _env_file=None)


def test_requires_database_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(ValidationError):
        Settings(app_env="local", _env_file=None)


def test_create_app_title() -> None:
    from app.main import create_app

    app = create_app(Settings(app_env="test", database_url=LOCAL_URL, _env_file=None))
    assert app.title == "AI Sales Workforce API"


def test_get_settings_exits_without_leaking_password(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    from app.core import config

    monkeypatch.setenv("DATABASE_URL", "mysql://user:SuperSecret123@db/x")
    monkeypatch.setattr(
        config.Settings, "model_config", {**config.Settings.model_config, "env_file": None}
    )
    config.get_settings.cache_clear()
    with pytest.raises(SystemExit) as exc:
        config.get_settings()
    config.get_settings.cache_clear()
    message = str(exc.value) + capsys.readouterr().err
    assert "database_url" in message
    assert "SuperSecret123" not in message
