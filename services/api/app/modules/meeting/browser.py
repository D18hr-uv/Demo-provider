"""P10-02/03 isolated demo browser (ADR-010, spec "Browser worker security").

One fresh Chromium per demo session: its own OS process with an environment that holds no
credentials, a throw-away profile, no downloads, popups, service workers or WebRTC. Every
connection — each redirect hop, websocket and sub-resource, loopback included — goes through the
egress proxy (``egress``), which resolves names once and connects only to vetted addresses; a
refused one is reported. A read-only demo sends nothing but GETs to real sites and types only in
the sample product. ``close()`` always ends with the browser gone; nothing persists.
"""

import asyncio
import os
import socket
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Protocol

from playwright.async_api import (
    Browser,
    BrowserContext,
    Page,
    Playwright,
    Route,
    async_playwright,
)
from playwright.async_api import Error as PlaywrightError

from app.modules.demos.schemas import ClickAction, FillAction, InspectAction, OpenAction
from app.modules.meeting.browser_policy import Resolver, is_public, origin
from app.modules.meeting.egress import EgressProxy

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


NO_WEBRTC = """
for (const k of ['RTCPeerConnection', 'webkitRTCPeerConnection', 'RTCDataChannel']) {
  try { Object.defineProperty(window, k, { value: undefined, configurable: false }); } catch (e) {}
}
"""
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class BrowserSession:
    def __init__(
        self,
        allowed_domains: list[str],
        sandbox_origins: list[str],
        on_blocked: BlockedHandler,
        timeout_ms: int = 10_000,
        resolve: Resolver = socket.getaddrinfo,
        marker: str | None = None,
        is_public: Callable[[str], bool] = is_public,
        read_only: bool = True,
    ) -> None:
        self.allowed_domains, self.sandbox_origins = allowed_domains, sandbox_origins
        self.on_blocked, self.timeout_ms, self.resolve = on_blocked, timeout_ms, resolve
        self.is_public, self.read_only = is_public, read_only
        self.marker = marker or uuid.uuid4().hex
        self._sandbox = {origin(o) for o in sandbox_origins}
        self._proxy: EgressProxy | None = None
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._blocked_nav: str | None = None
        self._refused: list[str] = []

    def _in_sandbox(self, url: str) -> bool:
        try:
            return origin(url) in self._sandbox
        except ValueError:
            return False

    def _proxy_blocked(self, url: str, reason: str) -> None:
        self._refused.append(url)
        self.on_blocked(url, reason)

    def _block(self, url: str, reason: str, navigation: bool) -> None:
        if navigation:
            self._blocked_nav = f"{url}: {reason}"
        self.on_blocked(url, reason)

    async def _guard(self, route: Route) -> None:
        """Cheap checks Chromium-side; the proxy decides every connection."""
        req = route.request
        nav = req.is_navigation_request() and req.frame == (
            self._page.main_frame if self._page else None
        )
        scheme = req.url.split(":", 1)[0].lower()
        if scheme not in ("http", "https"):
            self._block(req.url, f"scheme {scheme} is not allowed", nav)
            await route.abort("blockedbyclient")
            return
        if self.read_only and req.method not in SAFE_METHODS and not self._in_sandbox(req.url):
            self._block(req.url, "read-only demo: nothing is sent to a real site", nav)
            await route.abort("blockedbyclient")
            return
        await route.continue_()

    async def start(self) -> None:
        self._proxy = EgressProxy(
            self.allowed_domains,
            self.sandbox_origins,
            self._proxy_blocked,
            resolve=self.resolve,
            is_public=self.is_public,
            timeout=self.timeout_ms / 1000,
        )
        port = await self._proxy.start()
        self._pw = await async_playwright().start()
        self._browser = await self._pw.chromium.launch(
            headless=True,
            env=dict[str, str | float | bool](browser_env()),
            args=[
                f"--demo-session={self.marker}",
                # Every connection, loopback included, goes through the egress proxy.
                f"--proxy-server=http://127.0.0.1:{port}",
                "--proxy-bypass-list=<-loopback>",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--webrtc-ip-handling-policy=disable_non_proxied_udp",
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
        await self._context.add_init_script(NO_WEBRTC)
        await self._context.route("**/*", self._guard)
        self._page = await self._context.new_page()
        main = self._page

        async def no_popups(page: Page) -> None:
            if page is not main:
                await page.close()

        self._context.on("page", no_popups)

    def _landed_on_refused(self, page: Page) -> str | None:
        try:
            here = origin(page.url)
        except ValueError:
            return None
        for url in self._refused:
            try:
                if origin(url) == here:
                    return f"{url}: blocked"
            except ValueError:
                continue
        return None

    async def run(self, action: ActionT) -> ActionResult:
        page = self._page
        if page is None:
            raise ActionFailed("the browser is not running")
        self._blocked_nav = None
        self._refused = []
        text: str | None = None
        try:
            if isinstance(action, FillAction) and self.read_only and not self._in_sandbox(page.url):
                raise ActionFailed("read-only demo: typing is allowed only in the sample product")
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
            problem = self._blocked_nav or self._landed_on_refused(page)
            if problem:
                raise ActionFailed(problem)
        except (PlaywrightError, ActionFailed) as exc:
            reason = (
                exc.reason
                if isinstance(exc, ActionFailed)
                else self._blocked_nav or str(exc).splitlines()[0][:300]
            )
            # Leave nothing from a failed or refused page on screen for the next action.
            await asyncio.sleep(0.2)
            try:
                await page.goto("about:blank", timeout=2000)
            except PlaywrightError:
                pass
            raise ActionFailed(reason) from exc
        png = await page.screenshot(type="png", timeout=self.timeout_ms)
        return ActionResult(png=png, url=page.url, text=text)

    async def close(self, timeout: float = 5.0) -> None:
        """Always ends with no Chromium left: a close that hangs is followed by a hard kill."""
        browser, pw, proxy = self._browser, self._pw, self._proxy
        self._page = self._context = None
        self._browser = self._pw = self._proxy = None
        try:
            if browser is not None:
                try:
                    await asyncio.wait_for(browser.close(), timeout)
                except (PlaywrightError, TimeoutError):
                    await _kill(self.marker)
        finally:
            if pw is not None:
                try:
                    await asyncio.wait_for(pw.stop(), timeout)
                except (PlaywrightError, TimeoutError):
                    pass
            if proxy is not None:
                await proxy.close()


async def _kill(marker: str) -> None:
    proc = await asyncio.create_subprocess_exec(
        "pkill",
        "-9",
        "-f",
        f"--demo-session={marker}",
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
    )
    await proc.wait()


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
