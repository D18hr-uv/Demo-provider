"""P10 review fixes C1/C2/I1/I2/I4: every connection the demo browser makes goes through the
egress proxy (each redirect hop, websockets, WebRTC), names are resolved once and the vetted
address is the one connected to, read-only is enforced while the demo runs, and close never
leaves Chromium behind."""

import asyncio
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from typing import Any

import pytest
import uvicorn
from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.modules.demos.schemas import ClickAction, FillAction, OpenAction
from app.modules.meeting.browser import ActionFailed, BrowserSession
from app.modules.meeting.egress import EgressProxy
from app.sample_product.app import create_app
from tests.integration.test_browser_session import _chromium_ok, _free_port

pytestmark = pytest.mark.skipif(not _chromium_ok(), reason="Playwright Chromium not installed")


class Internal:
    """Stands in for an internal service (database, metadata): counts every TCP connection."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.hits = 0
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.hits += 1
            try:
                conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n\r\nINTERNAL")
            finally:
                conn.close()


def _serve(app: Any) -> tuple[uvicorn.Server, int]:
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    threading.Thread(target=server.run, daemon=True).start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    return server, port


@pytest.fixture(scope="module")
def env() -> Iterator[dict[str, Any]]:
    internal = Internal()
    ip = f"http://127.0.0.1:{internal.port}"
    app = create_app()

    @app.get("/hop1")
    def hop1() -> RedirectResponse:
        return RedirectResponse("/hop2", status_code=302)

    @app.get("/hop2")
    def hop2() -> RedirectResponse:
        return RedirectResponse(f"{ip}/x", status_code=302)

    @app.get("/backslash")
    def backslash() -> Response:
        return Response(status_code=302, headers={"Location": f"{ip}\\@example.com/bs"})

    @app.get("/turn", response_class=HTMLResponse)
    def turn() -> str:
        return (
            "<h1>rtc</h1><script>try{const pc=new RTCPeerConnection({iceServers:[{urls:"
            f"'turn:127.0.0.1:{internal.port}?transport=tcp',username:'u',credential:'p'}}]}});"
            "pc.createDataChannel('x');pc.createOffer().then(o=>pc.setLocalDescription(o));"
            "}catch(e){document.title='no-rtc'}</script>"
        )

    sandbox, sport = _serve(app)

    shop = create_app()
    posts: list[str] = []

    @shop.get("/form", response_class=HTMLResponse)
    def form() -> str:
        return (
            '<form method="post" action="/delete"><input id="q" name="q">'
            '<button id="go">Delete</button></form>'
        )

    @shop.post("/delete")
    async def delete(request: Request) -> str:
        posts.append((await request.body()).decode())
        return "deleted"

    shop_server, shop_port = _serve(shop)
    yield {
        "sandbox": f"http://127.0.0.1:{sport}",
        "internal": internal,
        "shop": f"http://shop.test:{shop_port}",
        "posts": posts,
    }
    sandbox.should_exit = shop_server.should_exit = True


# shop.test stands in for a tenant's real public site: it resolves to this computer, and the
# test treats that address as public. Everything else uses the real rules.
def _resolve(host: str, *_a: Any, **_k: Any) -> list[Any]:
    if host == "shop.test":
        return [(socket.AF_INET, 1, 6, "", ("127.0.0.1", 0))]
    raise socket.gaierror("unknown")


def _session(env: dict[str, Any], blocked: list[Any], read_only: bool = True) -> BrowserSession:
    return BrowserSession(
        ["shop.test", "example.com"],
        [env["sandbox"]],
        on_blocked=lambda u, r: blocked.append((u, r)),
        timeout_ms=4000,
        resolve=_resolve,
        is_public=lambda ip: True if ip == "127.0.0.1" else ip not in ("169.254.169.254",),
        read_only=read_only,
    )


def _run(coro: Any) -> Any:
    return asyncio.run(asyncio.wait_for(coro, 90))


def test_every_redirect_hop_is_checked(env: dict[str, Any]) -> None:
    before, blocked = env["internal"].hits, []

    async def go() -> None:
        b = _session(env, blocked)
        await b.start()
        try:
            for path in ("/hop1", "/backslash"):
                with pytest.raises(ActionFailed):
                    await b.run(OpenAction(type="open", url=env["sandbox"] + path, label="x"))
        finally:
            await b.close()

    _run(go())
    assert env["internal"].hits == before
    assert blocked


def test_webrtc_cannot_reach_internal_ports(env: dict[str, Any]) -> None:
    before, blocked = env["internal"].hits, []

    async def go() -> None:
        b = _session(env, blocked)
        await b.start()
        try:
            await b.run(OpenAction(type="open", url=env["sandbox"] + "/turn", label="rtc"))
            await asyncio.sleep(2)
        finally:
            await b.close()

    _run(go())
    assert env["internal"].hits == before


def test_read_only_blocks_typing_and_posting_on_a_real_site(env: dict[str, Any]) -> None:
    blocked: list[Any] = []

    async def go(read_only: bool) -> None:
        b = _session(env, blocked, read_only=read_only)
        await b.start()
        try:
            await b.run(OpenAction(type="open", url=env["shop"] + "/form", label="shop"))
            if read_only:
                with pytest.raises(ActionFailed):
                    await b.run(FillAction(type="fill", target="#q", value="x", label="box"))
                with pytest.raises(ActionFailed):
                    await b.run(ClickAction(type="click", target="#go", label="Delete"))
            else:
                await b.run(FillAction(type="fill", target="#q", value="x", label="box"))
                await b.run(ClickAction(type="click", target="#go", label="Delete"))
        finally:
            await b.close()

    _run(go(True))
    assert env["posts"] == []
    _run(go(False))
    assert env["posts"] == ["q=x"]


def test_close_kills_chromium_even_when_it_hangs(env: dict[str, Any]) -> None:
    async def go() -> str:
        b = _session(env, [])
        await b.start()
        await b.run(OpenAction(type="open", url=env["sandbox"] + "/", label="home"))

        async def hang() -> None:
            await asyncio.sleep(3600)

        assert b._browser is not None
        b._browser.close = hang  # type: ignore[method-assign]
        await b.close(timeout=1)
        return b.marker

    marker = _run(go())
    time.sleep(0.5)
    assert subprocess.run(["pgrep", "-f", marker], capture_output=True).returncode != 0


def test_proxy_resolves_once_and_connects_to_the_vetted_address() -> None:
    """DNS rebinding: the second answer (internal) is never asked for or used."""
    answers = iter([["93.184.216.34"], ["127.0.0.1"]])
    calls: list[str] = []
    connected: list[tuple[str, int]] = []

    def resolve(host: str, *_a: Any, **_k: Any) -> list[Any]:
        calls.append(host)
        return [(socket.AF_INET, 1, 6, "", (ip, 0)) for ip in next(answers)]

    async def connect(host: str, port: int) -> Any:
        connected.append((host, port))
        raise ConnectionRefusedError("test stops here")

    async def go() -> None:
        proxy = EgressProxy(
            ["rebind.example"], [], lambda u, r: None, resolve=resolve, connect=connect
        )
        port = await proxy.start()
        r, w = await asyncio.open_connection("127.0.0.1", port)
        w.write(b"CONNECT rebind.example:443 HTTP/1.1\r\nHost: rebind.example:443\r\n\r\n")
        await w.drain()
        await r.read(1024)
        w.close()
        await proxy.close()

    _run(go())
    assert calls == ["rebind.example"]
    assert connected == [("93.184.216.34", 443)]
