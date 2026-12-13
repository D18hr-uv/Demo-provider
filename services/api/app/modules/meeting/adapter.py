"""P9-01 meeting transport behind an adapter with a capability manifest (NFR-MAINT-004).

LiveKitAdapter talks to a LiveKit server: the local `livekit-server --dev` now, LiveKit Cloud later
by changing only the URL, key and secret. SimulatedAdapter is for tests and says so."""

import asyncio
import ipaddress
from collections.abc import Awaitable, Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import timedelta
from functools import lru_cache
from typing import Protocol
from urllib.parse import urlparse

from livekit import api

from app.core.config import get_settings

TOKEN_TTL_SECONDS = 900

# role -> (can_publish media, can_publish_data, can_subscribe). Least privilege (spec 3866, 4328).
ROOM_GRANTS: dict[str, tuple[bool, bool, bool]] = {
    "attendee": (True, True, True),
    "cohost": (True, True, True),
    "observer": (False, False, True),
    "ai-host": (False, True, True),
}


@dataclass(frozen=True)
class Capabilities:
    provider: str
    mode: str  # LOCAL | CLOUD | SIMULATED
    label: str
    video: bool
    audio: bool
    data: bool
    recording: bool
    voice: bool
    voice_reason: str


class MeetingAdapter(Protocol):
    url: str

    def capabilities(self) -> Capabilities: ...
    def ensure_room(self, name: str, max_participants: int) -> None: ...
    def token(
        self, room: str, identity: str, name: str, role: str, ttl_seconds: int = TOKEN_TTL_SECONDS
    ) -> str: ...
    def close_room(self, name: str) -> None: ...
    def healthy(self) -> bool: ...


def _is_local(url: str) -> bool:
    host = (urlparse(url).hostname or "").lower()
    if host in ("localhost",) or host.endswith(".local"):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private


def _voice() -> tuple[bool, str]:
    return False, "Voice is off: the budget flag for a voice provider is not enabled (text only)."


class LiveKitAdapter:
    def __init__(self, url: str, api_url: str, key: str, secret: str) -> None:
        self.url, self.api_url, self.key, self.secret = url, api_url, key, secret

    def capabilities(self) -> Capabilities:
        local = _is_local(self.url)
        voice, reason = _voice()
        # A LiveKit Cloud project for the prototype is a provider sandbox, not production.
        return Capabilities(
            provider="livekit",
            mode="LOCAL" if local else "SANDBOX",
            label="LOCAL — LiveKit on this computer" if local else "SANDBOX — LiveKit Cloud",
            video=True,
            audio=True,
            data=True,
            recording=False,
            voice=voice,
            voice_reason=reason,
        )

    def token(
        self, room: str, identity: str, name: str, role: str, ttl_seconds: int = TOKEN_TTL_SECONDS
    ) -> str:
        if role not in ROOM_GRANTS:
            raise ValueError(f"unknown room role {role!r}")
        publish, data, subscribe = ROOM_GRANTS[role]
        grants = api.VideoGrants(
            room_join=True,
            room=room,
            can_publish=publish,
            can_publish_data=data,
            can_subscribe=subscribe,
        )
        return (
            api.AccessToken(self.key, self.secret)
            .with_identity(identity)
            .with_name(name)
            .with_ttl(timedelta(seconds=min(ttl_seconds, TOKEN_TTL_SECONDS)))
            .with_grants(grants)
            .with_metadata(role)
            .to_jwt()
        )

    async def _call(self, coro_fn: Callable[[api.LiveKitAPI], Awaitable[object]]) -> object:
        lk = api.LiveKitAPI(self.api_url, self.key, self.secret)
        try:
            return await coro_fn(lk)
        finally:
            await lk.aclose()

    def _run(self, coro_fn: Callable[[api.LiveKitAPI], Awaitable[object]]) -> object:
        """Sync call. Inside a running event loop (the host worker) it runs on a helper thread."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(self._call(coro_fn))
        with ThreadPoolExecutor(max_workers=1) as pool:
            return pool.submit(asyncio.run, self._call(coro_fn)).result(timeout=15)

    def ensure_room(self, name: str, max_participants: int) -> None:
        self._run(
            lambda lk: lk.room.create_room(
                api.CreateRoomRequest(
                    name=name, max_participants=max_participants, empty_timeout=600
                )
            )
        )

    def close_room(self, name: str) -> None:
        try:
            self._run(lambda lk: lk.room.delete_room(api.DeleteRoomRequest(room=name)))
        except Exception:  # noqa: BLE001 — closing a room that is already gone is fine
            pass

    def healthy(self) -> bool:
        try:
            self._run(lambda lk: lk.room.list_rooms(api.ListRoomsRequest()))
        except Exception:  # noqa: BLE001
            return False
        return True


@dataclass
class SimulatedAdapter:
    """For tests: issues real-shaped tokens with the dev secret and records room calls."""

    url: str = "ws://simulated.invalid"
    rooms: list[str] = field(default_factory=list)
    closed: list[str] = field(default_factory=list)
    up: bool = True

    def capabilities(self) -> Capabilities:
        voice, reason = _voice()
        return Capabilities(
            "simulated",
            "SIMULATED",
            "SIMULATED — no real room",
            True,
            True,
            True,
            False,
            voice,
            reason,
        )

    def token(
        self, room: str, identity: str, name: str, role: str, ttl_seconds: int = TOKEN_TTL_SECONDS
    ) -> str:
        return LiveKitAdapter(self.url, self.url, "devkey", "secret").token(
            room, identity, name, role, ttl_seconds
        )

    def ensure_room(self, name: str, max_participants: int) -> None:
        if not self.up:
            raise ConnectionError("simulated meeting server is down")
        self.rooms.append(name)

    def close_room(self, name: str) -> None:
        self.closed.append(name)

    def healthy(self) -> bool:
        return self.up


@lru_cache
def get_adapter() -> MeetingAdapter:
    s = get_settings()
    if s.meeting_provider == "simulated":
        return SimulatedAdapter()
    return LiveKitAdapter(s.livekit_url, s.livekit_api_url, s.livekit_api_key, s.livekit_api_secret)
