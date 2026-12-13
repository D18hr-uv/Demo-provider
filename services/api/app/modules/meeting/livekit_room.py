"""RoomClient over a real LiveKit room (``livekit.rtc``). Messages are JSON data packets."""

import json
from typing import Any

from livekit import rtc

from app.modules.meeting.transport import DataHandler


class LiveKitRoom:
    def __init__(self) -> None:
        self.room = rtc.Room()
        self._handler: DataHandler | None = None

        @self.room.on("data_received")
        def _received(pkt: rtc.DataPacket) -> None:
            if self._handler is None or pkt.participant is None:
                return
            try:
                payload = json.loads(pkt.data.decode())
            except (ValueError, UnicodeDecodeError):
                return
            if isinstance(payload, dict):
                self._handler(
                    pkt.participant.identity, pkt.participant.name or "", pkt.topic or "", payload
                )

    async def connect(self, url: str, token: str) -> None:
        await self.room.connect(url, token)

    async def publish(self, topic: str, payload: dict[str, Any]) -> None:
        await self.room.local_participant.publish_data(
            json.dumps(payload).encode(), reliable=True, topic=topic
        )

    def on_data(self, handler: DataHandler) -> None:
        self._handler = handler

    async def disconnect(self) -> None:
        await self.room.disconnect()
