"""P9-04/05/07: the AI host joins once, discloses first, runs the published flow, answers from
approved knowledge or abstains, and stops the moment a person takes over."""

import asyncio
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoEvent, DemoSession
from app.modules.meeting import host
from app.modules.meeting.transport import FakeRoom
from tests.demo_helpers import approved_source
from tests.meeting_helpers import in_lobby, set_session

pytestmark = pytest.mark.usefixtures("no_worker")


class Clock:
    def __init__(self, at: datetime) -> None:
        self.at = at

    def __call__(self) -> datetime:
        return self.at


def _session(engine: Engine, sid: str) -> DemoSession:
    with Session(engine) as db:
        row = db.get(DemoSession, uuid.UUID(sid))
        assert row is not None
        db.expunge(row)
        return row


def _events(engine: Engine, sid: str) -> list[str]:
    with Session(engine) as db:
        return list(
            db.scalars(
                select(DemoEvent.event_type)
                .where(DemoEvent.session_id == uuid.UUID(sid))
                .order_by(DemoEvent.seq)
            )
        )


def _ready(api, clean_db: Engine, knowledge: bool = True):  # type: ignore[no-untyped-def]
    from tests.demo_helpers import demo_setup

    if knowledge:
        s = demo_setup(api)
        src = approved_source(s)
        from tests.demo_helpers import published_demo, schedule
        from tests.meeting_helpers import soon

        out = schedule(s, published_demo(s, knowledge_source_ids=[src["id"]]), soon()).json()[
            "data"
        ]
        token = out["join_url"].rsplit("/", 1)[1]
        g = api()
        g.post(
            f"/api/v1/public/demo-invites/{token}/join",
            json={"display_name": "Ana", "consent": True},
        )
        sess = out["session"]
    else:
        s, sess, _pt, g = in_lobby(api)
    set_session(clean_db, sess["id"], status="waiting")
    row = _session(clean_db, sess["id"])
    return s, sess, row


def _engine(clean_db: Engine, sid: str, clock: Clock, room: FakeRoom) -> host.HostEngine:
    # The worker claims a session before it starts a host for it.
    with Session(clean_db) as db:
        state = db.scalar(select(DemoSession.host_state).where(DemoSession.id == uuid.UUID(sid)))
    if state not in ("claimed", "connected"):
        set_session(clean_db, sid, host_state="claimed", host_worker_id="w-1")
    return host.HostEngine(clean_db, uuid.UUID(sid), room, "w-1", clock=clock, step_seconds=40)


def test_only_one_worker_claims_a_due_session(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db, knowledge=False)
    got: list[list[uuid.UUID]] = []
    barrier = threading.Barrier(2)

    def run(worker: str) -> None:
        with Session(clean_db) as db, db.begin():
            barrier.wait()
            got.append(host.claim_due(db, worker, datetime.now(UTC)))

    ts = [threading.Thread(target=run, args=(w,)) for w in ("w-1", "w-2")]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert sorted(len(x) for x in got) == [0, 1]
    with Session(clean_db) as db, db.begin():
        assert host.claim_due(db, "w-3", datetime.now(UTC)) == []
        # A crashed worker's lease (no heartbeat for 30 s) can be taken over.
        later = datetime.now(UTC) + timedelta(seconds=31)
        assert host.claim_due(db, "w-3", later) == [uuid.UUID(sess["id"])]


def test_disclosure_first_then_steps_and_live_at_start(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at - timedelta(minutes=2)), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    first = room.sent[0]
    assert first["topic"] == "chat" and first["payload"]["kind"] == "disclosure"
    assert "AI assistant" in first["payload"]["text"]
    assert _session(clean_db, sess["id"]).status == "waiting"
    assert not [m for m in room.sent if m["topic"] == "stage"]
    clock.at = row.start_at
    asyncio.run(eng.tick())
    assert _session(clean_db, sess["id"]).status == "live"
    stages = [m["payload"] for m in room.sent if m["topic"] == "stage"]
    assert stages and stages[0]["index"] == 0 and stages[0]["kind"] == "welcome"
    clock.at += timedelta(seconds=41)
    asyncio.run(eng.tick())
    assert [m["payload"]["index"] for m in room.sent if m["topic"] == "stage"] == [0, 1]
    assert _session(clean_db, sess["id"]).current_step == 1
    ev = _events(clean_db, sess["id"])
    assert ev.count("host.joined") == 1 and ev.count("step.shown") == 2


def test_answers_from_knowledge_or_abstains(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    room.receive("p-1", "Ana", "question", {"text": "How much does the Starter plan cost?"})
    room.receive("p-2", "Ben", "question", {"text": "Can it fly a helicopter?"})
    asyncio.run(eng.tick())
    answers = [m["payload"] for m in room.sent if m["payload"].get("kind") == "answer"]
    assert len(answers) == 2
    assert "49" in answers[0]["text"] and answers[0]["sources"] and not answers[0]["abstained"]
    assert answers[1]["abstained"] and "person" in answers[1]["text"]
    assert answers[0]["question"] == "How much does the Starter plan cost?"
    ev = _events(clean_db, sess["id"])
    assert ev.count("question.asked") == 2 and ev.count("answer.given") == 2


def test_takeover_pauses_everything_until_returned(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    asyncio.run(eng.tick())
    before = len(room.sent)
    r = s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/takeover", headers=s["h"])
    assert r.status_code == 200, r.text
    clock.at += timedelta(seconds=90)
    room.receive("p-1", "Ana", "question", {"text": "How much does the Starter plan cost?"})
    asyncio.run(eng.tick())
    assert len(room.sent) == before
    assert "host.paused" in _events(clean_db, sess["id"])
    s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/return-to-ai", headers=s["h"])
    asyncio.run(eng.tick())
    after = [m["payload"] for m in room.sent[before:]]
    assert not any(p.get("kind") == "answer" for p in after)  # it was the presenter's question
    assert any(p.get("type") == "stage" for p in after)


def test_end_time_completes_and_closes_the_room(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    asyncio.run(eng.tick())
    clock.at = row.end_at
    assert asyncio.run(eng.tick()) is False
    done = _session(clean_db, sess["id"])
    assert done.status == "completed" and done.host_state == "ended"
    assert sim.closed == [f"demo-{sess['id']}"]


def test_no_attendee_means_no_live_session(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    from sqlalchemy import update

    from app.modules.demos.models import DemoParticipant

    s, sess, row = _ready(api, clean_db)
    with Session(clean_db) as db, db.begin():
        db.execute(update(DemoParticipant).values(left_at=datetime.now(UTC)))
    clock, room = Clock(row.start_at + timedelta(minutes=1)), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    asyncio.run(eng.tick())
    assert _session(clean_db, sess["id"]).status == "waiting"


def test_rejoin_after_lost_worker_is_recorded_once(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock = Clock(row.start_at)
    asyncio.run(_engine(clean_db, sess["id"], clock, FakeRoom()).start())
    room2 = FakeRoom()
    asyncio.run(_engine(clean_db, sess["id"], clock, room2).start())
    ev = _events(clean_db, sess["id"])
    assert ev.count("host.joined") == 1 and ev.count("host.rejoined") == 1
    assert room2.sent[0]["payload"]["kind"] == "disclosure"


def _unused(x: Any) -> None:
    _ = x


def test_late_guest_is_greeted_with_the_disclosure_and_current_step(
    api, clean_db: Engine, sim
) -> None:  # type: ignore[no-untyped-def]
    s, sess, row = _ready(api, clean_db)
    clock, room = Clock(row.start_at), FakeRoom()
    eng = _engine(clean_db, sess["id"], clock, room)
    asyncio.run(eng.start())
    asyncio.run(eng.tick())
    before = len(room.sent)
    room.join("p-9", "Ben")
    room.join("ai-host", "Maya")  # the host itself is not greeted
    asyncio.run(eng.tick())
    new = [m["payload"] for m in room.sent[before:]]
    greet = [p for p in new if p.get("kind") == "disclosure"]
    assert len(greet) == 1 and "Ben" in greet[0]["text"] and "AI assistant" in greet[0]["text"]
    assert any(p.get("type") == "stage" and p["index"] == 0 for p in new)
    assert _events(clean_db, sess["id"]).count("step.shown") == 1
