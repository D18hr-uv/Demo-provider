"""P9 final-review fixes: cloud mode is storable, lost leases stop a host, a stuck publish cannot
block a takeover, a host that falls back mid-demo still ends the session, questions asked while a
person presents go to that person, one guest cannot flood the room, revoked links get no room."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.modules.demos import scheduler
from app.modules.demos.models import DemoEvent, DemoInvite
from app.modules.meeting import adapter as adapter_mod
from app.modules.meeting import host, host_worker
from app.modules.meeting.transport import FakeRoom
from tests.integration.test_host_engine import Clock, _engine, _events, _ready, _session
from tests.meeting_helpers import in_lobby, room_token, set_session

pytestmark = pytest.mark.usefixtures("no_worker")


class CloudAdapter(adapter_mod.LiveKitAdapter):
    def ensure_room(self, name: str, max_participants: int) -> None:
        return None

    def healthy(self) -> bool:
        return True


@pytest.mark.parametrize(
    ("url", "mode"),
    [
        ("wss://acme-10.livekit.cloud", "SANDBOX"),
        ("ws://10.0.0.5:7880", "LOCAL"),
        ("ws://127.0.0.1:7880", "LOCAL"),
    ],
)
def test_provider_mode_is_a_stored_room_mode(url: str, mode: str) -> None:
    from app.modules.demos.models import ROOM_MODES

    caps = adapter_mod.LiveKitAdapter(url, url, "k", "s" * 32).capabilities()
    assert caps.mode == mode and caps.mode in ROOM_MODES


def test_cloud_room_token_is_issued_and_saved(api, clean_db: Engine, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    cloud = CloudAdapter("wss://acme.livekit.cloud", "https://acme.livekit.cloud", "k", "s" * 32)
    monkeypatch.setattr(adapter_mod, "get_adapter", lambda: cloud)
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="waiting")
    r = room_token(guest, pt)
    assert r.status_code == 200, r.text
    assert _session(clean_db, sess["id"]).provider_mode == "SANDBOX"


def test_host_that_lost_its_claim_does_not_join(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    sid = uuid.UUID(sess["id"])
    with Session(clean_db) as db, db.begin():
        assert host.claim_due(db, "w-1", datetime.now(UTC)) == [sid]

    class SlowRoom(FakeRoom):
        async def connect(self, url: str, token: str) -> None:
            # While A connects, its lease runs out and worker B takes the session.
            set_session(clean_db, sess["id"], host_worker_id="w-2", host_state="connected")
            await super().connect(url, token)

    room = SlowRoom()
    asyncio.run(
        host_worker.run_session(clean_db, sid, "w-1", lambda: room, retry_delays=(), max_ticks=2)
    )
    after = _session(clean_db, sess["id"])
    assert after.host_worker_id == "w-2"
    assert room.sent == []
    assert "host.joined" not in _events(clean_db, sess["id"])


def test_host_that_lost_its_lease_publishes_nothing(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    before = len(room.sent)
    set_session(clean_db, sess["id"], host_worker_id="w-2")
    said = asyncio.run(eng._say("chat", {"kind": "answer", "text": "x"}, "answer.given"))
    assert said is False and len(room.sent) == before


def test_retries_keep_the_lease(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    sid = uuid.UUID(sess["id"])
    old = datetime.now(UTC) - timedelta(seconds=25)
    with Session(clean_db) as db, db.begin():
        assert host.claim_due(db, "w-1", old) == [sid]
    seen: list[datetime | None] = []

    class Watching(FakeRoom):
        async def connect(self, url: str, token: str) -> None:
            seen.append(_session(clean_db, sess["id"]).host_heartbeat_at)
            await super().connect(url, token)

    room = Watching(fail_connects=2)
    asyncio.run(
        host_worker.run_session(
            clean_db, sid, "w-1", lambda: room, retry_delays=(0, 0), max_ticks=0
        )
    )
    # Before the last attempt the lease was renewed, so no other worker could take it over.
    assert len(seen) == 3 and seen[-1] is not None and seen[-1] > old + timedelta(seconds=20)


def test_stuck_publish_gives_up_and_frees_the_session(
    api, clean_db: Engine, sim, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    monkeypatch.setattr(host, "PUBLISH_TIMEOUT", 0.2)
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())

    async def stuck(topic: str, payload: dict[str, Any]) -> None:
        await asyncio.sleep(30)

    room.publish = stuck  # type: ignore[method-assign]
    said = asyncio.run(asyncio.wait_for(eng._say("chat", {"text": "x"}, "answer.given"), 5))
    assert said is False
    assert "answer.given" not in _events(clean_db, sess["id"])
    # The row lock is gone: a takeover goes straight through.
    r = s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/takeover", headers=s["h"])
    assert r.status_code == 200, r.text


def test_fallback_after_going_live_degrades_and_the_scheduler_ends_it(
    api, clean_db: Engine, sim
) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    sid = uuid.UUID(sess["id"])
    set_session(clean_db, sess["id"], status="live", host_worker_id="w-1", host_state="claimed")
    with Session(clean_db) as db, db.begin():
        host.mark_fallback(db, sid, "w-1", "room unreachable")
    mid = _session(clean_db, sess["id"])
    assert mid.status == "degraded" and mid.host_state == "fallback"
    scheduler.tick(clean_db, now=row.end_at + timedelta(minutes=1))
    done = _session(clean_db, sess["id"])
    assert done.status == "failed" and done.end_reason == "HOST_FAILED"
    with Session(clean_db) as db:
        invites = db.scalars(select(DemoInvite).where(DemoInvite.session_id == sid)).all()
        assert invites and all(i.revoked_at is not None for i in invites)
    assert f"demo-{sid}" in sim.closed


def test_live_session_whose_host_vanished_is_ended_after_its_end_time(
    api, clean_db: Engine, sim
) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    set_session(clean_db, sess["id"], status="live", host_state="connected", host_worker_id="w-9")
    scheduler.tick(clean_db, now=row.end_at + timedelta(minutes=1))
    done = _session(clean_db, sess["id"])
    assert done.status == "completed" and done.host_state == "ended"


def test_questions_during_takeover_go_to_the_presenter_not_the_ai(
    api, clean_db: Engine, sim
) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    asyncio.run(eng.tick())
    s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/takeover", headers=s["h"])
    room.receive("p-1", "Ana", "question", {"text": "How much does the Starter plan cost?"})
    asyncio.run(eng.tick())
    s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/return-to-ai", headers=s["h"])
    asyncio.run(eng.tick())
    assert not [m for m in room.sent if m["payload"].get("kind") == "answer"]
    with Session(clean_db) as db:
        ev = db.scalars(
            select(DemoEvent).where(
                DemoEvent.session_id == uuid.UUID(sess["id"]),
                DemoEvent.event_type == "question.asked",
            )
        ).one()
    assert ev.data_redacted.get("for_presenter") is True


def test_one_guest_cannot_flood_the_host(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    for i in range(10):
        room.receive("p-1", "Ana", "question", {"text": f"Spam {i}?"})
    room.receive("p-2", "Ben", "question", {"text": "When is support available?"})
    asyncio.run(eng.tick())
    answers = [m["payload"] for m in room.sent if m["payload"].get("kind") == "answer"]
    assert [a["asked_by"] for a in answers] == ["Ana", "Ben"]
    clock.at += timedelta(seconds=6)
    room.receive("p-1", "Ana", "question", {"text": "One more?"})
    asyncio.run(eng.tick())
    answers = [m["payload"] for m in room.sent if m["payload"].get("kind") == "answer"]
    assert len(answers) == 3


def test_revoked_link_gets_no_room_token(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="waiting")
    with Session(clean_db) as db, db.begin():
        db.execute(update(DemoInvite).values(revoked_at=datetime.now(UTC)))
    r = room_token(guest, pt)
    assert r.status_code == 404


def test_question_asked_during_takeover_stays_the_presenters_after_hand_back(
    api, clean_db: Engine, sim
) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    asyncio.run(eng.tick())
    s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/takeover", headers=s["h"])
    room.receive("p-1", "Ana", "question", {"text": "How much does the Starter plan cost?"})
    # The host only gets to the question after the hand-back.
    s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/return-to-ai", headers=s["h"])
    asyncio.run(eng.tick())
    assert not [m for m in room.sent if m["payload"].get("kind") == "answer"]
    room.receive("p-2", "Ben", "question", {"text": "How much does the Starter plan cost?"})
    asyncio.run(eng.tick())
    assert [
        m["payload"]["asked_by"] for m in room.sent if m["payload"].get("kind") == "answer"
    ] == ["Ben"]
