"""P8-04/05/07 shared sessions, hashed invites, booking links, cancel and the event trace."""

import hashlib
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos import lifecycle
from app.modules.demos.models import DemoInvite, DemoSession
from tests.demo_helpers import create_demo, demo_setup, patch, published_demo, schedule


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _future(days: int = 3, hour: int = 10) -> str:
    d = datetime.now(UTC).date() + timedelta(days=days)
    return datetime(d.year, d.month, d.day, hour, tzinfo=UTC).isoformat()


def test_unpublished_demo_cannot_be_scheduled(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    r = schedule(s, create_demo(s), _future())
    assert r.status_code == 422 and r.json()["error"]["code"] == "DEMO_NOT_PUBLISHED"


def test_schedule_returns_link_once_and_stores_hash(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = published_demo(s)
    r = schedule(s, d, _future(), capacity=8)
    assert r.status_code == 201, r.text
    out = r.json()["data"]
    token = out["join_url"].rsplit("/", 1)[1]
    assert out["session"]["status"] == "scheduled" and out["session"]["demo_version"] == 1
    assert out["session"]["capacity"] == 8 and out["session"]["provider_mode"] == "PLANNED"
    with Session(clean_db) as db:
        inv = db.scalars(select(DemoInvite)).one()
    assert inv.token_hash == hashlib.sha256(token.encode()).hexdigest()
    assert token not in str(inv.__dict__)
    detail = s["c"].get(f"/api/v1/demo-sessions/{out['session']['id']}", headers=s["h"]).json()
    assert token not in str(detail) and detail["data"]["invites"][0]["state"] == "active"


def test_overlapping_session_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = published_demo(s)
    assert schedule(s, d, _future()).status_code == 201
    r = schedule(s, d, _future())
    assert r.status_code == 409 and r.json()["error"]["code"] == "SLOT_TAKEN"


def test_past_start_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    r = schedule(s, published_demo(s), (datetime.now(UTC) - timedelta(hours=1)).isoformat())
    assert r.status_code == 422


def test_session_keeps_its_version_after_republish(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = published_demo(s)
    sess = schedule(s, d, _future()).json()["data"]["session"]
    d = patch(s, d, objective="New").json()["data"]
    s["c"].post(f"/api/v1/demos/{d['id']}/publish", headers=s["h"])
    got = s["c"].get(f"/api/v1/demo-sessions/{sess['id']}", headers=s["h"]).json()["data"]
    assert got["demo_version"] == 1


def test_cancel_revokes_invites_and_frees_time(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = published_demo(s)
    sess = schedule(s, d, _future()).json()["data"]["session"]
    r = s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/cancel", headers=s["h"], json={})
    assert r.status_code == 200 and r.json()["data"]["status"] == "cancelled"
    assert r.json()["data"]["invites"][0]["state"] == "revoked"
    assert schedule(s, d, _future()).status_code == 201
    again = s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/cancel", headers=s["h"], json={})
    assert again.status_code == 409 and again.json()["error"]["code"] == "ILLEGAL_TRANSITION"
    ev = s["c"].get(f"/api/v1/demo-sessions/{sess['id']}/events", headers=s["h"]).json()["data"]
    assert [e["event_type"] for e in ev] == ["session.scheduled", "session.cancelled"]


def test_role_invite_and_revoke(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    sess = schedule(s, published_demo(s), _future()).json()["data"]["session"]
    r = s["c"].post(
        f"/api/v1/demo-sessions/{sess['id']}/invites",
        headers=s["h"],
        json={"role": "observer", "label": "Sales lead", "max_uses": 1},
    )
    assert r.status_code == 201, r.text
    inv = r.json()["data"]
    assert inv["invite"]["role"] == "observer" and "/join/" in inv["join_url"]
    r = s["c"].post(f"/api/v1/demo-invites/{inv['invite']['id']}/revoke", headers=s["h"])
    assert r.status_code == 200 and r.json()["data"]["state"] == "revoked"


def test_booking_link_rotates(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = published_demo(s)
    a = s["c"].post(f"/api/v1/demos/{d['id']}/booking-link", headers=s["h"]).json()["data"]
    b = s["c"].post(f"/api/v1/demos/{d['id']}/booking-link", headers=s["h"]).json()["data"]
    assert a["url"] != b["url"] and b["active"] is True
    got = s["c"].get(f"/api/v1/demos/{d['id']}/booking-link", headers=s["h"]).json()["data"]
    assert got["url"] == b["url"]
    s["c"].delete(f"/api/v1/demos/{d['id']}/booking-link", headers=s["h"])
    assert (
        s["c"].get(f"/api/v1/demos/{d['id']}/booking-link", headers=s["h"]).json()["data"] is None
    )


def test_other_tenant_cannot_see_sessions(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    other = demo_setup(api, email="other@x.test")
    sess = schedule(s, published_demo(s), _future()).json()["data"]["session"]
    r = other["c"].get(f"/api/v1/demo-sessions/{sess['id']}", headers=other["h"])
    assert r.status_code == 404
    assert other["c"].get("/api/v1/demo-sessions", headers=other["h"]).json()["data"] == []


def test_illegal_transition_raises(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    sess = schedule(s, published_demo(s), _future()).json()["data"]["session"]
    with Session(clean_db) as db, db.begin():
        row = db.get(DemoSession, __import__("uuid").UUID(sess["id"]))
        assert row is not None
        with pytest.raises(AppError) as e:
            lifecycle.transition(db, row, "live")
        assert e.value.code == "ILLEGAL_TRANSITION"
