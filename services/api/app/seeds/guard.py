"""Safety guard for destructive local resets. Run: uv run python -m app.seeds.guard"""

from sqlalchemy.engine import make_url

from app.core.config import Settings, get_settings

RESETTABLE_DATABASES = frozenset({"aisw_dev"})


def assert_resettable(settings: Settings) -> None:
    database = make_url(settings.database_url).database
    if settings.app_env != "local" or database not in RESETTABLE_DATABASES:
        raise SystemExit(
            f"Refusing to reset: APP_ENV={settings.app_env!r}, database={database!r}. "
            f"Only APP_ENV='local' with {sorted(RESETTABLE_DATABASES)} may be reset."
        )


if __name__ == "__main__":
    assert_resettable(get_settings())
    print("reset guard: ok")
