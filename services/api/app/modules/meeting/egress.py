"""P10 egress proxy for the demo browser (spec "Browser worker security", review fixes C1/C2/I1).

Chromium is started with every connection forced through this proxy, loopback included. So each
navigation, redirect hop, sub-resource, websocket and WebRTC relay connection arrives here with
the host name exactly as Chromium understood it, and is decided here:

- the sandbox origin (exact scheme, host and port) is allowed;
- otherwise the host must be a name on the demo's allowed list (never an IP address), it is
  resolved ONCE, every address must be public, and the connection goes to that vetted address.
  Chromium never resolves names itself, so a second (rebound) DNS answer is never used.

Anything else is refused and reported through ``on_blocked``.
"""

import asyncio
import ipaddress
import logging
import socket
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlsplit

from app.modules.meeting.browser_policy import Resolver, host_allowed, is_public, origin

log = logging.getLogger(__name__)

Connect = Callable[[str, int], Awaitable[tuple[asyncio.StreamReader, asyncio.StreamWriter]]]
HEAD_LIMIT = 64 * 1024


class Refused(Exception):
    pass


def _strip(host: str) -> str:
    return host.strip("[]").rstrip(".").lower()


class EgressProxy:
    def __init__(
        self,
        allowed_domains: list[str],
        sandbox_origins: list[str],
        on_blocked: Callable[[str, str], None],
        resolve: Resolver = socket.getaddrinfo,
        is_public: Callable[[str], bool] = is_public,
        connect: Connect | None = None,
        timeout: float = 10.0,
    ) -> None:
        self.allowed = [d.lower().rstrip(".") for d in allowed_domains]
        self.sandbox = {origin(o) for o in sandbox_origins}
        self.on_blocked, self.resolve, self.public = on_blocked, resolve, is_public
        self.connect: Connect = connect or (lambda h, p: asyncio.open_connection(h, p))
        self.timeout = timeout
        self._server: asyncio.Server | None = None
        self._tasks: set[asyncio.Task[Any]] = set()

    async def start(self) -> int:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        return int(self._server.sockets[0].getsockname()[1])

    async def close(self) -> None:
        if self._server is not None:
            self._server.close()
            self._server = None
        for t in list(self._tasks):
            t.cancel()

    async def vet(self, schemes: tuple[str, ...], host: str, port: int) -> str:
        """The address to connect to, or Refused. Resolves at most once."""
        host = _strip(host)
        if any(f"{s}://{host}:{port}" in self.sandbox for s in schemes):
            if not _is_ip(host):
                return await self._resolve_one(host, require_public=False)
            return host
        if _is_ip(host):
            raise Refused("IP addresses are not allowed")
        if not host_allowed(host, self.allowed):
            raise Refused(f"{host} is not on the allowed list")
        return await self._resolve_one(host, require_public=True)

    async def _resolve_one(self, host: str, require_public: bool) -> str:
        try:
            infos = await asyncio.to_thread(self.resolve, host, None)
        except (OSError, UnicodeError) as exc:
            raise Refused(f"{host} does not resolve") from exc
        ips = [str(i[4][0]).split("%", 1)[0] for i in infos]
        if not ips:
            raise Refused(f"{host} does not resolve")
        if require_public and not all(self.public(ip) for ip in ips):
            raise Refused(f"{host} resolves to a private or internal address")
        return ips[0]

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        task = asyncio.current_task()
        if task is not None:
            self._tasks.add(task)
        url = "?"
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), self.timeout)
            if len(head) > HEAD_LIMIT:
                raise Refused("request too large")
            line, _, rest = head.partition(b"\r\n")
            method, target, version = line.decode("latin-1").split(" ", 2)
            if method == "CONNECT":
                host, _, port_s = target.rpartition(":")
                port = int(port_s)
                url = f"https://{_strip(host)}:{port}"
                # A tunnel carries https or a websocket: the sandbox origin may be either.
                ip = await self.vet(("https", "http"), host, port)
                up_r, up_w = await asyncio.wait_for(self.connect(ip, port), self.timeout)
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                await writer.drain()
            else:
                parts = urlsplit(target)
                if parts.scheme not in ("http", "ws"):
                    raise Refused(f"scheme {parts.scheme or 'none'} is not allowed")
                host = parts.hostname or ""
                port = parts.port or 80
                url = f"http://{_strip(host)}:{port}{parts.path}"
                ip = await self.vet(("http",), host, port)
                up_r, up_w = await asyncio.wait_for(self.connect(ip, port), self.timeout)
                path = parts.path or "/"
                if parts.query:
                    path += "?" + parts.query
                headers = [
                    h
                    for h in rest.split(b"\r\n")
                    if h and not h.lower().startswith((b"proxy-", b"connection:"))
                ]
                up_w.write(
                    f"{method} {path} {version}\r\n".encode("latin-1")
                    + b"\r\n".join([*headers, b"Connection: close"])
                    + b"\r\n\r\n"
                )
                await up_w.drain()
            await asyncio.gather(_pipe(reader, up_w), _pipe(up_r, writer))
        except Refused as exc:
            self.on_blocked(url, str(exc))
            await _refuse(writer)
        except (OSError, ValueError, asyncio.IncompleteReadError, TimeoutError):
            await _refuse(writer)
        except asyncio.CancelledError:
            writer.close()
            raise
        finally:
            if task is not None:
                self._tasks.discard(task)


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


async def _refuse(writer: asyncio.StreamWriter) -> None:
    try:
        writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        await writer.drain()
    except OSError:
        pass
    writer.close()


async def _pipe(src: asyncio.StreamReader, dst: asyncio.StreamWriter) -> None:
    try:
        while data := await src.read(65536):
            dst.write(data)
            await dst.drain()
    except OSError:
        pass
    finally:
        try:
            dst.close()
        except OSError:
            pass
