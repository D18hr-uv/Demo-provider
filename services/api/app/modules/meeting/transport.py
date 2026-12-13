"""The room connection the AI host uses, behind a small interface so the host logic is testable
without a media server. Messages are JSON on named topics: ``chat`` (host messages and answers),
``stage`` (the step being shown) and ``question`` (guests asking)."""

from collections.abc import Callable
from typing import Any, Protocol

DataHandler = Callable[[str, str, str, dict[str, Any]], None]  # identity, name, topic, payload
JoinHandler = Callable[[str, str], None]  # identity, name


class RoomClient(Protocol):
    async def connect(self, url: str, token: str) -> None: ...
    async def publish(self, topic: str, payload: dict[str, Any]) -> None: ...
    def on_data(self, handler: DataHandler) -> None: ...
    def on_join(self, handler: JoinHandler) -> None: ...
    async def disconnect(self) -> None: ...


class FakeRoom:
    """In-memory room for tests: records what the host publishes; ``receive`` injects messages."""

    def __init__(self, fail_connects: int = 0) -> None:
        self.sent: list[dict[str, Any]] = []
        self.connected = False
        self.fail_connects = fail_connects
        self._handler: DataHandler | None = None
        self._join: JoinHandler | None = None

    async def connect(self, url: str, token: str) -> None:
        if self.fail_connects > 0:
            self.fail_connects -= 1
            raise ConnectionError("room unreachable")
        self.connected = True

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        self.sent.append({"topic": topic, "payload": payload})

    def on_data(self, handler: DataHandler) -> None:
        self._handler = handler

    def on_join(self, handler: JoinHandler) -> None:
        self._join = handler

    def join(self, identity: str, name: str) -> None:
        assert self._join is not None
        self._join(identity, name)

    def receive(self, identity: str, name: str, topic: str, payload: dict[str, Any]) -> None:
        assert self._handler is not None
        self._handler(identity, name, topic, payload)

    async def disconnect(self) -> None:
        self.connected = False
