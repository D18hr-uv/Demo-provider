"""P10-02/03 the demo browser: real actions on the sample product, nothing outside the allowlist,
no credentials in the browser, nothing left running afterwards."""

import asyncio
import socket
import subprocess
import threading
import time
import uuid
from collections.abc import Iterator

import pytest
import uvicorn
from fastapi.responses import HTMLResponse, RedirectResponse

from app.modules.demos.schemas import ClickAction, FillAction, InspectAction, OpenAction
from app.modules.meeting.browser import ActionFailed, BrowserSession, browser_env
from app.sample_product.app import create_app


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def sandbox() -> Iterator[str]:
    app = create_app()

    @app.get("/escape/redirect")
    def redirect() -> RedirectResponse:
        return RedirectResponse("http://169.254.169.254/latest/meta-data/", status_code=302)

    @app.get("/escape/fetch", response_class=HTMLResponse)
    def fetch_db() -> HTMLResponse:
        return HTMLResponse(
            "<h1>probe</h1><script>fetch('http://127.0.0.1:5432/').catch(()=>{});"
            "const w=new WebSocket('ws://127.0.0.1:7880/');</script>"
        )

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    t.join(5)


def _chromium_ok() -> bool:
    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            return bool(p.chromium.executable_path)
    except Exception:  # noqa: BLE001
        return False


pytestmark = pytest.mark.skipif(not _chromium_ok(), reason="Playwright Chromium not installed")


def test_four_real_actions_on_the_sample_product(sandbox: str) -> None:
    async def run() -> list[bytes]:
        b = BrowserSession([], [sandbox], on_blocked=lambda u, r: None)
        await b.start()
        try:
            shots = [
                (
                    await b.run(
                        OpenAction(type="open", url=f"{sandbox}/approvals", label="Approvals")
                    )
                ).png,
                (
                    await b.run(
                        ClickAction(
                            type="click", target="[data-demo=open-AP-1001]", label="AP-1001"
                        )
                    )
                ).png,
                (
                    await b.run(
                        ClickAction(type="click", target="[data-demo=approve]", label="Approve")
                    )
                ).png,
            ]
            seen = await b.run(
                InspectAction(type="inspect", target="[data-demo=status]", label="status")
            )
            assert seen.text == "Approved"
            shots.append(seen.png)
            await b.run(OpenAction(type="open", url=f"{sandbox}/search", label="Customers"))
            await b.run(
                FillAction(
                    type="fill", target="[data-demo=search]", value="Kestrel", label="search"
                )
            )
            return shots
        finally:
            await b.close()

    shots = asyncio.run(asyncio.wait_for(run(), 60))
    assert len(shots) == 4 and all(s.startswith(b"\x89PNG") for s in shots)


def test_redirect_and_requests_to_internal_addresses_are_blocked(sandbox: str) -> None:
    blocked: list[tuple[str, str]] = []

    async def run() -> None:
        b = BrowserSession([], [sandbox], on_blocked=lambda u, r: blocked.append((u, r)))
        await b.start()
        try:
            with pytest.raises(ActionFailed):
                await b.run(OpenAction(type="open", url=f"{sandbox}/escape/redirect", label="x"))
            await b.run(OpenAction(type="open", url=f"{sandbox}/escape/fetch", label="probe"))
            await asyncio.sleep(1.0)
            with pytest.raises(ActionFailed):
                await b.run(OpenAction(type="open", url="http://169.254.169.254/", label="meta"))
        finally:
            await b.close()

    asyncio.run(asyncio.wait_for(run(), 60))
    urls = [u for u, _ in blocked]
    assert any("169.254.169.254" in u for u in urls)
    assert any("127.0.0.1:5432" in u for u in urls)
    assert any("127.0.0.1:7880" in u for u in urls)


def test_missing_element_fails_cleanly(sandbox: str) -> None:
    async def run() -> None:
        b = BrowserSession([], [sandbox], on_blocked=lambda u, r: None, timeout_ms=1500)
        await b.start()
        try:
            await b.run(OpenAction(type="open", url=f"{sandbox}/", label="home"))
            with pytest.raises(ActionFailed):
                await b.run(ClickAction(type="click", target="[data-demo=nope]", label="nothing"))
        finally:
            await b.close()

    asyncio.run(asyncio.wait_for(run(), 60))


def test_browser_has_no_credentials_and_is_gone_after_close(sandbox: str, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret@db/x")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "shh")
    env = browser_env()
    assert "DATABASE_URL" not in env and "LIVEKIT_API_SECRET" not in env
    marker = uuid.uuid4().hex

    async def run() -> None:
        b = BrowserSession([], [sandbox], on_blocked=lambda u, r: None, marker=marker)
        await b.start()
        await b.run(OpenAction(type="open", url=f"{sandbox}/", label="home"))
        assert subprocess.run(["pgrep", "-f", marker], capture_output=True).returncode == 0
        await b.close()
        await b.close()  # idempotent

    asyncio.run(asyncio.wait_for(run(), 60))
    time.sleep(0.5)
    assert subprocess.run(["pgrep", "-f", marker], capture_output=True).returncode != 0
