"""P10-02/03 isolated demo browser (ADR-010, spec "Browser worker security").

One fresh Chromium per demo session: its own OS process with an environment that holds no
credentials, a throw-away profile, no downloads, popups or service workers. Every request and
websocket — including each redirect hop — goes through the egress guard (``browser_policy``); a
blocked one is aborted and reported. ``close()`` kills the browser; nothing persists.
"""

import asyncio
import os
import socket
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urljoin

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    Route,
    WebSocketRoute,
    async_playwright,
)
from playwright.async_api import Error as PlaywrightError

from app.modules.demos.schemas import ClickAction, FillAction, InspectAction, OpenAction
from app.modules.meeting.browser_policy import Resolver, check_url

ActionT = OpenAction | ClickAction | FillAction | InspectAction
BlockedHandler = Callable[[str, str], None]
SAFE_ENV = ("PATH", "HOME", "TMPDIR", "LANG")
HIGHLIGHT = (
    "el => { el.scrollIntoView({block: 'center'}); el.style.outline = '4px solid #f5a623'; }"
)


class ActionFailed(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ActionResult:
    png: bytes
    url: str
    text: str | None = None


class BrowserLike(Protocol):
    async def start(self) -> None: ...
    async def run(self, action: ActionT) -> ActionResult: ...
    async def close(self) -> None: ...


def browser_env() -> dict[str, str]:
    """Only what Chromium needs to start — never database, API or provider credentials."""
    return {k: os.environ[k] for k in SAFE_ENV if k in os.environ}


class BrowserSession:
    def __init__(
        self,
        allowed_domains: list[str],
        sandbox_origins: list[str],
        on_blocked: BlockedHandler,
        timeout_ms: int = 10_000,
        resolve: Resolver = socket.getaddrinfo,
        marker: str | None = None,
    ) -> None:
        self.allowed_domains, self.sandbox_origins = allowed_domains, sandbox_origins
        self.on_blocked, self.timeout_ms, self.resolve = on_blocked, timeout_ms, resolve
        self.marker = marker or uuid.uuid4().hex
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._blocked_nav: str | None = None

    async def _verdict(self, url: str) -> tuple[bool, str]:
        v = await asyncio.to_thread(
            check_url, url, self.allowed_domains, self.sandbox_origins, self.resolve
        )
        return v.allowed, v.reason

    def _block(self, url: str, reason: str, navigation: bool) -> None:
        if navigation:
            self._blocked_nav = f"{url}: {reason}"
        self.on_blocked(url, reason)

    async def _guard(self, route: Route) -> None:
        req = route.request
        nav = req.is_navigation_request() and req.frame == (
            self._page.main_frame if self._page else None
        )
        ok, reason = await self._verdict(req.url)
        if not ok:
            self._block(req.url, reason, nav)
            await route.abort("blockedbyclient")
            return
        try:
            # Fetch without following redirects so every hop is checked before the browser sees it.
            resp = await route.fetch(max_redirects=0, timeout=self.timeout_ms)
        except PlaywrightError:
            await route.abort("failed")
            return
        location = resp.headers.get("location")
        if 300 <= resp.status < 400 and location:
            target = urljoin(req.url, location)
            ok, reason = await self._verdict(target)
            if not ok:
                self._block(target, reason, nav)
                await route.abort("blockedbyclient")
                return
        await route.fulfill(response=resp)

    async def _guard_ws(self, ws: WebSocketRoute) -> None:
        ok, reason = await self._verdict(ws.url.replace("ws", "http", 1))
        if not ok:
            self.on_blocked(ws.url, reason)
            await ws.close(code=1008, reason="blocked")
            return
        ws.connect_to_server()

    async def start(self) -> None:
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=True,
            env=dict[str, str | float | bool](browser_env()),
            args=[
                f"--demo-session={self.marker}",
                "--disable-extensions",
                "--no-first-run",
                "--disable-background-networking",
                "--disable-sync",
            ],
        )
        self._context = await self._browser.new_context(
            accept_downloads=False,
            service_workers="block",
            viewport={"width": 1280, "height": 800},
        )
        self._context.set_default_timeout(self.timeout_ms)
        await self._context.route("**/*", self._guard)
        await self._context.route_web_socket("**/*", self._guard_ws)
        self._page = await self._context.new_page()
        main = self._page

        async def no_popups(page: Page) -> None:
            if page is not main:
                await page.close()

        self._context.on("page", no_popups)

    async def run(self, action: ActionT) -> ActionResult:
        page = self._page
        if page is None:
            raise ActionFailed("the browser is not running")
        self._blocked_nav = None
        text: str | None = None
        try:
            if isinstance(action, OpenAction):
                await page.goto(action.url, wait_until="load", timeout=self.timeout_ms)
            elif isinstance(action, ClickAction):
                await page.locator(action.target).first.click(timeout=self.timeout_ms)
                await page.wait_for_load_state("load", timeout=self.timeout_ms)
            elif isinstance(action, FillAction):
                await page.locator(action.target).first.fill(action.value, timeout=self.timeout_ms)
            else:
                el = page.locator(action.target).first
                await el.wait_for(state="visible", timeout=self.timeout_ms)
                await el.evaluate(HIGHLIGHT)
                text = (await el.inner_text(timeout=self.timeout_ms)).strip()[:500]
        except PlaywrightError as exc:
            reason = self._blocked_nav or str(exc).splitlines()[0][:300]
            if isinstance(action, OpenAction):
                # A blocked navigation leaves Chromium's error page committing late; reset the
                # page so it cannot interrupt the next action.
                await asyncio.sleep(0.2)
                try:
                    await page.goto("about:blank", timeout=2000)
                except PlaywrightError:
                    pass
            raise ActionFailed(reason) from exc
        if self._blocked_nav:
            raise ActionFailed(self._blocked_nav)
        png = await page.screenshot(type="png", timeout=self.timeout_ms)
        return ActionResult(png=png, url=page.url, text=text)

    async def close(self) -> None:
        browser, pw = self._browser, self._pw
        self._page = self._context = None
        self._browser = self._pw = None
        if browser is not None:
            try:
                await browser.close()
            except PlaywrightError:
                pass
        if pw is not None:
            await pw.stop()


class FakeBrowser:
    """For engine tests: records actions, returns a tiny PNG, fails on request."""

    PNG = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00"
        b"\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05\x18\xd8N\x00"
        b"\x00\x00\x00IEND\xaeB`\x82"
    )

    def __init__(self, fail_on: int | None = None) -> None:
        self.done: list[Any] = []
        self.started = self.closed = False
        self.fail_on = fail_on

    async def start(self) -> None:
        self.started = True

    async def run(self, action: ActionT) -> ActionResult:
        if self.fail_on is not None and len(self.done) == self.fail_on:
            raise ActionFailed("element not found")
        self.done.append(action)
        text = "Approved" if isinstance(action, InspectAction) else None
        return ActionResult(png=self.PNG, url="http://127.0.0.1:8300/", text=text)

    async def close(self) -> None:
        self.closed = True
