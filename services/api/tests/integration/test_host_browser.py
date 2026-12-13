"""P10-03/04/05: the AI host runs a step's browser actions, guests see each as a screenshot with a
caption, every action is recorded and metered, a failure falls back to the step text."""

import asyncio
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoShot
from app.modules.knowledge.storage import ObjectStore
from app.modules.meeting import host
from app.modules.meeting.browser import FakeBrowser
from app.modules.meeting.transport import FakeRoom
from app.modules.usage.models import UsageEvent
from tests.demo_helpers import create_demo, demo_setup
from tests.integration.test_host_engine import Clock, _events, _session
from tests.meeting_helpers import set_session, soon

pytestmark = pytest.mark.usefixtures("no_worker")

ACTIONS = [
    {"type": "open", "url": "http://127.0.0.1:8300/approvals", "label": "Approvals"},
    {"type": "click", "target": "[data-demo=open-AP-1001]", "label": "request AP-1001"},
    {"type": "inspect", "target": "[data-demo=status]", "label": "the status"},
]


def _browser_demo(api, clean_db: Engine, base: str | None = None):  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    actions = (
        ACTIONS
        if base is None
        else [
            {"type": "open", "url": f"{base}/approvals", "label": "Approvals"},
            {"type": "click", "target": "[data-demo=open-AP-1001]", "label": "AP-1001"},
            {"type": "click", "target": "[data-demo=approve]", "label": "Approve"},
            {"type": "inspect", "target": "[data-demo=status]", "label": "the status"},
        ]
    )
    steps = [
        {"kind": "welcome", "title": "Hi"},
        {
            "kind": "section",
            "title": "Approvals",
            "config": {"text": "Approvals in one place.", "actions": actions},
        },
        {"kind": "closing", "title": "Bye"},
    ]
    assert (
        s["c"]
        .put(f"/api/v1/demos/{d['id']}/steps", headers=s["h"], json={"steps": steps})
        .status_code
        == 200
    )
    r = s["c"].post(f"/api/v1/demos/{d['id']}/publish", headers=s["h"])
    assert r.status_code == 200, r.text
    out = (
        s["c"]
        .post(
            f"/api/v1/demos/{d['id']}/sessions",
            headers=s["h"],
            json={"start_at": soon(), "timezone": "UTC"},
        )
        .json()["data"]
    )
    token = out["join_url"].rsplit("/", 1)[1]
    g = api()
    pt = g.post(
        f"/api/v1/public/demo-invites/{token}/join", json={"display_name": "Ana", "consent": True}
    ).json()["data"]["participant_token"]
    sess = out["session"]
    set_session(clean_db, sess["id"], status="waiting", host_state="claimed", host_worker_id="w-1")
    return s, sess, g, pt


def _engine(
    clean_db: Engine, sid: str, clock: Clock, room: FakeRoom, browser: FakeBrowser, tmp_path: Path
) -> host.HostEngine:
    eng = host.HostEngine(
        clean_db,
        uuid.UUID(sid),
        room,
        "w-1",
        clock=clock,
        step_seconds=40,
        browser_factory=lambda domains, origins, on_blocked: browser,
        store=ObjectStore(tmp_path / "storage"),
    )
    eng.action_dwell = 0  # tests that time the pause set it themselves
    return eng


def _run_to_browser_step(eng: host.HostEngine, clock: Clock) -> None:
    asyncio.run(eng.start())
    asyncio.run(eng.tick())  # live, welcome
    clock.at += timedelta(seconds=41)
    asyncio.run(eng.tick())  # section with actions


def test_actions_become_captioned_screenshots_events_and_usage(
    api, clean_db: Engine, sim, tmp_path: Path
) -> None:  # type: ignore[no-untyped-def]
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room, browser = Clock(row.start_at), FakeRoom(), FakeBrowser()
    eng = _engine(clean_db, sess["id"], clock, room, browser, tmp_path)
    _run_to_browser_step(eng, clock)
    shots = [m["payload"] for m in room.sent if m["payload"].get("kind") == "browser"]
    who = s["agent"]["name"]
    assert [p["caption"] for p in shots] == [
        f"{who} opened Approvals",
        f"{who} clicked request AP-1001",
        f"{who} pointed at the status: Approved",
    ]
    assert len(browser.done) == 3 and browser.started
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(DemoShot)) == 3
        assert (
            db.scalar(
                select(func.count())
                .select_from(UsageEvent)
                .where(UsageEvent.feature == "browser.action")
            )
            == 3
        )
    assert _events(clean_db, sess["id"]).count("browser.action") == 3
    # The guest can fetch the screenshot; it is a PNG.
    r = g.get(
        f"/api/v1/public/demo-room/shots/{shots[0]['shot_id']}", headers={"X-Participant-Token": pt}
    )
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert r.headers["cache-control"] == "private, no-store"
    # Staff too.
    r = s["c"].get(
        f"/api/v1/demo-sessions/{sess['id']}/shots/{shots[0]['shot_id']}", headers=s["h"]
    )
    assert r.status_code == 200


def test_running_again_does_not_double_count_usage(
    api, clean_db: Engine, sim, tmp_path: Path
) -> None:  # type: ignore[no-untyped-def]
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock = Clock(row.start_at)
    _run_to_browser_step(
        _engine(clean_db, sess["id"], clock, FakeRoom(), FakeBrowser(), tmp_path), clock
    )
    with Session(clean_db) as db:
        n = db.scalar(
            select(func.count())
            .select_from(UsageEvent)
            .where(UsageEvent.feature == "browser.action")
        )
    assert n == 3


def test_failure_falls_back_to_the_step_text_and_closes_the_browser(
    api, clean_db: Engine, sim, tmp_path: Path
) -> None:  # type: ignore[no-untyped-def]
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room, browser = Clock(row.start_at), FakeRoom(), FakeBrowser(fail_on=1)
    eng = _engine(clean_db, sess["id"], clock, room, browser, tmp_path)
    _run_to_browser_step(eng, clock)
    assert browser.closed
    ev = _events(clean_db, sess["id"])
    assert ev.count("browser.action") == 1 and "browser.failed" in ev
    last_stage = [m["payload"] for m in room.sent if m["topic"] == "stage"][-1]
    assert last_stage.get("kind") != "browser" and last_stage["text"] == "Approvals in one place."
    # The demo goes on.
    clock.at += timedelta(seconds=41)
    asyncio.run(eng.tick())
    assert [m["payload"] for m in room.sent if m["topic"] == "stage"][-1]["title"] == "Bye"


def test_takeover_stops_the_remaining_actions(api, clean_db: Engine, sim, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room = Clock(row.start_at), FakeRoom()

    class TakenOver(FakeBrowser):
        async def run(self, action: Any):  # type: ignore[no-untyped-def]
            result = await super().run(action)
            if len(self.done) == 1:
                s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/takeover", headers=s["h"])
            return result

    browser = TakenOver()
    eng = _engine(clean_db, sess["id"], clock, room, browser, tmp_path)
    _run_to_browser_step(eng, clock)
    assert len(browser.done) == 1
    assert not [m for m in room.sent if m["payload"].get("kind") == "browser"]


def test_end_closes_the_browser(api, clean_db: Engine, sim, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room, browser = Clock(row.start_at), FakeRoom(), FakeBrowser()
    eng = _engine(clean_db, sess["id"], clock, room, browser, tmp_path)
    _run_to_browser_step(eng, clock)
    clock.at = row.end_at
    assert asyncio.run(eng.tick()) is False
    assert browser.closed


def test_shot_of_another_session_is_not_found(api, clean_db: Engine, sim, tmp_path: Path) -> None:  # type: ignore[no-untyped-def]
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room = Clock(row.start_at), FakeRoom()
    _run_to_browser_step(_engine(clean_db, sess["id"], clock, room, FakeBrowser(), tmp_path), clock)
    shot = [m["payload"] for m in room.sent if m["payload"].get("kind") == "browser"][0]["shot_id"]
    # A guest of a different session (new demo, new tenant) asks for this shot.
    other = demo_setup(api, email="o2@x.test")
    d = create_demo(other)
    other["c"].post(f"/api/v1/demos/{d['id']}/publish", headers=other["h"])
    out = (
        other["c"]
        .post(
            f"/api/v1/demos/{d['id']}/sessions",
            headers=other["h"],
            json={"start_at": soon(), "timezone": "UTC"},
        )
        .json()["data"]
    )
    tok = out["join_url"].rsplit("/", 1)[1]
    g3 = api()
    pt3 = g3.post(
        f"/api/v1/public/demo-invites/{tok}/join", json={"display_name": "Eve", "consent": True}
    ).json()["data"]["participant_token"]
    r = g3.get(f"/api/v1/public/demo-room/shots/{shot}", headers={"X-Participant-Token": pt3})
    assert r.status_code == 404
    r = other["c"].get(
        f"/api/v1/demo-sessions/{out['session']['id']}/shots/{shot}", headers=other["h"]
    )
    assert r.status_code == 404


def test_each_screenshot_stays_up_and_the_step_timer_starts_after_the_actions(  # type: ignore[no-untyped-def]
    api, clean_db: Engine, sim, tmp_path: Path
) -> None:
    """Guests must be able to follow: the host pauses on each screenshot, and the step's own
    time starts only once its actions are done."""
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room = Clock(row.start_at), FakeRoom()
    waits: list[float] = []

    async def sleep(seconds: float) -> None:
        waits.append(seconds)
        clock.at += timedelta(seconds=seconds)

    eng = _engine(clean_db, sess["id"], clock, room, FakeBrowser(), tmp_path)
    eng.action_dwell, eng.sleep = 2.5, sleep
    _run_to_browser_step(eng, clock)
    assert waits == [2.5, 2.5]  # between actions; the last one stays up for the step
    # 40 s after the actions finished, not after the step was first shown.
    clock.at += timedelta(seconds=39)
    asyncio.run(eng.tick())
    assert [m["payload"] for m in room.sent if m["topic"] == "stage"][-1]["title"] == "Approvals"
    clock.at += timedelta(seconds=2)
    asyncio.run(eng.tick())
    assert [m["payload"] for m in room.sent if m["topic"] == "stage"][-1]["title"] == "Bye"


class _Hangs(FakeBrowser):
    def __init__(self, where: str) -> None:
        super().__init__()
        self.where = where

    async def start(self) -> None:
        if self.where == "start":
            await asyncio.sleep(3600)
        if self.where == "crash":
            raise RuntimeError("chromium did not start")
        await super().start()

    async def run(self, action: Any):  # type: ignore[no-untyped-def]
        if self.where == "run":
            await asyncio.sleep(3600)
        return await super().run(action)


@pytest.mark.parametrize("where", ["start", "run", "crash"])
def test_a_hung_or_broken_browser_falls_back_to_the_step_text(  # type: ignore[no-untyped-def]
    api, clean_db: Engine, sim, tmp_path: Path, where: str
) -> None:
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room, browser = Clock(row.start_at), FakeRoom(), _Hangs(where)
    eng = _engine(clean_db, sess["id"], clock, room, browser, tmp_path)
    eng.browser_deadline = 0.2
    asyncio.run(asyncio.wait_for(_async_run_to_browser_step(eng, clock), 10))
    ev = _events(clean_db, sess["id"])
    assert "browser.failed" in ev
    last_stage = [m["payload"] for m in room.sent if m["topic"] == "stage"][-1]
    assert last_stage.get("kind") != "browser" and last_stage["text"] == "Approvals in one place."


async def _async_run_to_browser_step(eng: host.HostEngine, clock: Clock) -> None:
    await eng.start()
    await eng.tick()
    clock.at += timedelta(seconds=41)
    await eng.tick()


def test_questions_are_answered_between_actions(  # type: ignore[no-untyped-def]
    api, clean_db: Engine, sim, tmp_path: Path
) -> None:
    """A guest asking mid-walkthrough is answered before the walkthrough ends (review I3)."""
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room = Clock(row.start_at), FakeRoom()

    class Asks(FakeBrowser):
        async def run(self, action: Any):  # type: ignore[no-untyped-def]
            if not self.done:
                room.receive("p-1", "Ana", "question", {"text": "What does this page show?"})
            return await super().run(action)

    eng = _engine(clean_db, sess["id"], clock, room, Asks(), tmp_path)
    _run_to_browser_step(eng, clock)
    kinds = [m["payload"].get("kind") for m in room.sent if m["topic"] in ("chat", "stage")]
    first_answer = kinds.index("answer")
    last_browser = len(kinds) - 1 - kinds[::-1].index("browser")
    assert first_answer < last_browser


def test_ending_mid_walkthrough_stops_actions_and_saves_nothing_more(  # type: ignore[no-untyped-def]
    api, clean_db: Engine, sim, tmp_path: Path
) -> None:
    """Staff end during an action: no further screenshot is stored or shown (review I4)."""
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room = Clock(row.start_at), FakeRoom()

    class Ended(FakeBrowser):
        async def run(self, action: Any):  # type: ignore[no-untyped-def]
            result = await super().run(action)
            if len(self.done) == 1:
                r = s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/end", headers=s["h"], json={})
                assert r.status_code == 200, r.text
            return result

    browser = Ended()
    eng = _engine(clean_db, sess["id"], clock, room, browser, tmp_path)
    _run_to_browser_step(eng, clock)
    assert len(browser.done) == 1
    assert not [m for m in room.sent if m["payload"].get("kind") == "browser"]
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(DemoShot)) == 0
    assert "host.paused" not in _events(clean_db, sess["id"])


def test_actions_stop_at_the_scheduled_end(  # type: ignore[no-untyped-def]
    api, clean_db: Engine, sim, tmp_path: Path
) -> None:
    s, sess, g, pt = _browser_demo(api, clean_db)
    row = _session(clean_db, sess["id"])
    clock, room, browser = Clock(row.start_at), FakeRoom(), FakeBrowser()

    async def sleep(seconds: float) -> None:
        clock.at = row.end_at  # the walkthrough ran into the end of the slot

    eng = _engine(clean_db, sess["id"], clock, room, browser, tmp_path)
    eng.sleep = sleep
    _run_to_browser_step(eng, clock)
    assert len(browser.done) == 1
