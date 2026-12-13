"""P9-07 host worker: bounded retries, then the static-presentation fallback; real LiveKit."""

import asyncio
import json
import uuid
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoEvent, DemoSession
from app.modules.meeting import adapter as adapter_mod
from app.modules.meeting import host_worker
from app.modules.meeting.transport import FakeRoom
from tests.demo_helpers import approved_source, demo_setup, published_demo, schedule
from tests.meeting_helpers import room_token, set_session, soon

pytestmark = pytest.mark.usefixtures("no_worker")


def _shared_with_guest(api) -> tuple[dict[str, Any], dict[str, Any], str, Any]:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    src = approved_source(s)
    out = schedule(s, published_demo(s, knowledge_source_ids=[src["id"]]), soon()).json()["data"]
    token = out["join_url"].rsplit("/", 1)[1]
    g = api()
    pt = g.post(
        f"/api/v1/public/demo-invites/{token}/join", json={"display_name": "Ana", "consent": True}
    ).json()["data"]["participant_token"]
    return s, out["session"], pt, g


def test_unreachable_room_falls_back_after_bounded_retries(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, g = _shared_with_guest(api)
    set_session(clean_db, sess["id"], status="waiting")
    room = FakeRoom(fail_connects=99)
    sid = uuid.UUID(sess["id"])
    from datetime import UTC, datetime

    from app.modules.meeting import host

    with Session(clean_db) as db, db.begin():
        assert host.claim_due(db, "w-1", datetime.now(UTC)) == [sid]
    asyncio.run(host_worker.run_session(clean_db, sid, "w-1", lambda: room, retry_delays=(0, 0, 0)))
    with Session(clean_db) as db:
        row = db.get(DemoSession, sid)
        assert row is not None and row.host_state == "fallback"
        kinds = db.scalars(select(DemoEvent.event_type).where(DemoEvent.session_id == sid)).all()
    assert "host.fallback" in kinds and "host.joined" not in kinds
    assert room.sent == []
    d = room_token(g, pt).json()["data"]
    assert d["host_state"] == "fallback"


def test_claims_and_runs_due_sessions_once(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, g = _shared_with_guest(api)
    set_session(clean_db, sess["id"], status="waiting")
    rooms: list[FakeRoom] = []

    def factory() -> FakeRoom:
        rooms.append(FakeRoom())
        return rooms[-1]

    started = asyncio.run(host_worker.poll_once(clean_db, "w-1", factory, max_ticks=1))
    again = asyncio.run(host_worker.poll_once(clean_db, "w-2", factory, max_ticks=1))
    assert started == 1 and again == 0
    assert rooms[0].sent[0]["payload"]["kind"] == "disclosure"


def test_real_livekit_room_guest_hears_host(api, clean_db: Engine, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    real = adapter_mod.LiveKitAdapter(
        "ws://127.0.0.1:7880", "http://127.0.0.1:7880", "devkey", "secret"
    )
    if not real.healthy():
        pytest.skip("LiveKit is not running (make dev-livekit)")
    monkeypatch.setattr(adapter_mod, "get_adapter", lambda: real)
    from livekit import rtc

    from app.modules.meeting.livekit_room import LiveKitRoom

    s, sess, pt, g = _shared_with_guest(api)
    set_session(clean_db, sess["id"], status="waiting")
    tok = room_token(g, pt).json()["data"]
    assert tok["provider_mode"] == "LOCAL"
    set_session(clean_db, sess["id"], host_state="claimed", host_worker_id="w-live")

    async def scenario() -> list[dict[str, Any]]:
        got: list[dict[str, Any]] = []
        guest = rtc.Room()

        @guest.on("data_received")
        def _(pkt: rtc.DataPacket) -> None:
            got.append(json.loads(pkt.data.decode()))

        await guest.connect(tok["url"], tok["token"])
        task = asyncio.create_task(
            host_worker.run_session(
                clean_db,
                uuid.UUID(sess["id"]),
                "w-live",
                LiveKitRoom,
                max_ticks=8,
                tick_seconds=0.5,
            )
        )
        for _ in range(40):
            if got:
                break
            await asyncio.sleep(0.25)
        await guest.local_participant.publish_data(
            json.dumps({"text": "How much does the Starter plan cost?"}).encode(),
            reliable=True,
            topic="question",
        )
        await task
        await guest.disconnect()
        return got

    got = asyncio.run(asyncio.wait_for(scenario(), 60))
    assert got and got[0]["kind"] == "disclosure"
    answers = [m for m in got if m.get("kind") == "answer"]
    assert answers and "49" in answers[0]["text"]
