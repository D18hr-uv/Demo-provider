"""P11-06 privacy regression: no API response a tenant's own owner can fetch, and no log line,
ever carries a credential (NFR-SEC-004: secrets never in logs, analytics or client bundles)."""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.main import create_app
from tests.demo_helpers import approved_source, published_demo
from tests.integration.test_route_sweep import PARAM, PUBLIC, _routes, _tenant_ids
from tests.orchestration_helpers import agent, setup

SECRET = "LKSECRET-sentinel-7f3a9c"


def test_no_response_or_log_carries_a_credential(  # type: ignore[no-untyped-def]
    test_settings: Settings, clean_db: Engine, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    app = create_app(
        test_settings.model_copy(
            update={"livekit_api_secret": SECRET, "storage_dir": tmp_path / "storage"}
        )
    )

    def api() -> TestClient:
        return TestClient(app, raise_server_exceptions=False)

    s: dict[str, Any] = setup(api)
    s["agent"] = agent(s, "demo_host")
    approved_source(s)
    published_demo(s)
    session_cookie = next(iter(s["c"].cookies.values()))
    with clean_db.connect() as conn:
        hashes = conn.execute(text("SELECT password_hash FROM users")).scalars().all()
    forbidden = [SECRET, session_cookie, *hashes, "password_hash"]

    ids = _tenant_ids(clean_db, s["tenant"]["id"])
    found = []
    for method, path in _routes(s["c"]):
        if method != "GET" or any(p.search(path) for p in PUBLIC):
            continue
        for rid in ids if PARAM.search(path) else [""]:
            r = s["c"].get(PARAM.sub(rid, path), headers=s["h"])
            for f in forbidden:
                if f in r.text:
                    found.append(f"{path}: {f[:12]}…")
    assert found == []
    out = capsys.readouterr()
    logs = out.out + out.err
    assert not [f[:12] for f in forbidden[:-1] if f in logs]  # no credential in any log line
