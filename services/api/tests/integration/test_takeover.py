"""P9-06 human control: takeover pauses the AI, return-to-AI is explicit, end closes the room."""

import uuid

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoEvent, DemoInvite, DemoSession
from app.modules.meeting import control
from tests.conftest import add_member, register
from tests.meeting_helpers import in_lobby, set_session

pytestmark = pytest.mark.usefixtures("no_worker")


def _url(sess: dict, action: str) -> str:  # type: ignore[type-arg]
    return f"/api/v1/demo-sessions/{sess['id']}/{action}"


def _may_act(engine: Engine, sid: str) -> bool:
    with Session(engine) as db:
        return control.ai_may_act(db, uuid.UUID(sid))


def test_takeover_then_return(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="live")
    assert _may_act(clean_db, sess["id"]) is True
    r = s["c"].post(_url(sess, "takeover"), headers=s["h"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["controller"] == "human"
    assert _may_act(clean_db, sess["id"]) is False
    r = s["c"].post(_url(sess, "takeover"), headers=s["h"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "ALREADY_HUMAN"
    r = s["c"].post(_url(sess, "return-to-ai"), headers=s["h"])
    assert r.status_code == 200 and r.json()["data"]["controller"] == "ai"
    assert s["c"].post(_url(sess, "return-to-ai"), headers=s["h"]).status_code == 409
    with Session(clean_db) as db:
        kinds = db.scalars(select(DemoEvent.event_type).order_by(DemoEvent.seq)).all()
    assert "control.taken_over" in kinds and "control.returned" in kinds


def test_emergency_stop_pauses_ai_and_blocks_return(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="live")
    s["c"].post(_url(sess, "takeover"), headers=s["h"])
    r = s["c"].post(
        "/api/v1/governance/emergency-stop",
        headers=s["h"],
        json={"active": True, "reason": "Testing the stop"},
    )
    assert r.status_code == 200, r.text
    r = s["c"].post(_url(sess, "return-to-ai"), headers=s["h"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "EMERGENCY_STOP"
    set_session(clean_db, sess["id"], controller="ai")
    assert _may_act(clean_db, sess["id"]) is False


def test_ai_may_not_act_outside_an_open_session(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    assert _may_act(clean_db, sess["id"]) is False  # still scheduled
    set_session(clean_db, sess["id"], status="cancelled")
    assert _may_act(clean_db, sess["id"]) is False


def test_end_live_session_completes_closes_room_and_revokes(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="live")
    r = s["c"].post(_url(sess, "end"), headers=s["h"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "completed"
    assert sim.closed == [f"demo-{sess['id']}"]
    with Session(clean_db) as db:
        row = db.get(DemoSession, uuid.UUID(sess["id"]))
        assert row is not None and row.host_state == "ended"
        assert all(i.revoked_at is not None for i in db.scalars(select(DemoInvite)))
    assert s["c"].post(_url(sess, "end"), headers=s["h"]).status_code == 409


def test_analyst_cannot_take_over(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="live")
    other = api()
    u = register(other, "analyst@example.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "analyst")
    h = {"X-Tenant-ID": s["tenant"]["id"]}
    for action in ("takeover", "return-to-ai", "end"):
        assert other.post(_url(sess, action), headers=h).status_code == 403
