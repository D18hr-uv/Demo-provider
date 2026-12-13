"""P10: the host engine drives a real Chromium against the real sample product, end to end."""

import asyncio
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine

from app.modules.knowledge.storage import ObjectStore
from app.modules.meeting import host
from app.modules.meeting.browser import BrowserSession
from app.modules.meeting.transport import FakeRoom
from tests.integration.test_browser_session import _chromium_ok, sandbox  # noqa: F401, F811
from tests.integration.test_host_browser import _browser_demo
from tests.integration.test_host_engine import Clock, _events, _session

pytestmark = [
    pytest.mark.usefixtures("no_worker"),
    pytest.mark.skipif(not _chromium_ok(), reason="Playwright Chromium not installed"),
]


def test_real_browser_runs_every_action(  # type: ignore[no-untyped-def]
    api,
    clean_db: Engine,
    sim,
    tmp_path: Path,
    sandbox: str,  # noqa: F811
    monkeypatch,  # noqa: F811
) -> None:
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "demo_sandbox_origins", [sandbox])
    s, sess, g, pt = _browser_demo(api, clean_db, base=sandbox)
    row = _session(clean_db, sess["id"])
    clock, room = Clock(row.start_at), FakeRoom()

    def factory(domains: list[str], origins: list[str], on_blocked: Any) -> BrowserSession:
        return BrowserSession(domains, origins, on_blocked, timeout_ms=5000)

    eng = host.HostEngine(
        clean_db,
        uuid.UUID(sess["id"]),
        room,
        "w-1",
        clock=clock,
        step_seconds=40,
        browser_factory=factory,
        store=ObjectStore(tmp_path / "storage"),
    )
    eng.action_dwell = 0.2

    async def go() -> None:
        await eng.start()
        await eng.tick()
        clock.at += timedelta(seconds=41)
        await eng.tick()
        await eng.close_browser()

    asyncio.run(asyncio.wait_for(go(), 60))
    ev = _events(clean_db, sess["id"])
    assert ev.count("browser.action") == 4, ev
    caps = [m["payload"]["caption"] for m in room.sent if m["payload"].get("kind") == "browser"]
    assert caps[-1].endswith(": Approved")
