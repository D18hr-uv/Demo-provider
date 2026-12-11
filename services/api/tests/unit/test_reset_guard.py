"""PDF reset rule: confirm environment is local and database name matches allowlist."""

import pytest

from app.core.config import Settings
from app.seeds.guard import assert_resettable

BASE = "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/"


def test_allows_local_dev_db() -> None:
    assert_resettable(Settings(app_env="local", database_url=BASE + "aisw_dev", _env_file=None))


@pytest.mark.parametrize(
    ("env", "db"), [("test", "aisw_dev"), ("local", "aisw_prod"), ("local", "postgres")]
)
def test_refuses_everything_else(env: str, db: str) -> None:
    with pytest.raises(SystemExit):
        assert_resettable(Settings(app_env=env, database_url=BASE + db, _env_file=None))  # type: ignore[arg-type]
