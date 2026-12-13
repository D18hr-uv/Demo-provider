"""P8 final-review fixes: published version on public paths, reschedule keeps links alive,
per-visitor booking limits, only the guest's own link manages a booking, readable slot labels."""

from datetime import datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoInvite, DemoSession
from tests.demo_helpers import book, booking_link, demo_setup, open_all_week, patch, published_demo


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _ready(api) -> tuple[dict[str, Any], dict[str, Any], str, Any]:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    open_all_week(s)
    demo = published_demo(s)
    return s, demo, booking_link(s, demo), api()


def _slots(visitor: Any, key: str) -> list[dict[str, Any]]:
    r = visitor.get(f"/api/v1/public/book/{key}", params={"tz": "Europe/London"})
    assert r.status_code == 200, r.text
    return r.json()["data"]["slots"]  # type: ignore[no-any-return]


def _token(out: Any) -> str:
    return str(out.json()["data"]["join_url"].rsplit("/", 1)[1])


def test_public_paths_use_the_published_version(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, demo, key, visitor = _ready(api)
    r = patch(s, demo, duration_minutes=60, description="Half-written draft words")
    assert r.status_code == 200, r.text
    page = visitor.get(f"/api/v1/public/book/{key}").json()["data"]
    assert page["demo"]["duration_minutes"] == 30
    assert "draft" not in page["demo"]["description"]
    slot = page["slots"][0]["start_at"]
    token = _token(book(visitor, key, slot))
    with Session(clean_db) as db:
        sess = db.scalars(select(DemoSession)).one()
        assert sess.end_at - sess.start_at == timedelta(minutes=30)
        assert sess.demo_version == 1
    d = visitor.get(f"/api/v1/public/demo-invites/{token}").json()["data"]
    assert d["demo"]["duration_minutes"] == 30
    assert "draft" not in d["demo"]["description"]


def test_reschedule_extends_the_guests_links(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, demo, key, visitor = _ready(api)
    slots = _slots(visitor, key)
    token = _token(book(visitor, key, slots[0]["start_at"]))
    later = slots[-1]["start_at"]
    r = visitor.post(f"/api/v1/public/demo-invites/{token}/reschedule", json={"start_at": later})
    assert r.status_code == 200, r.text
    with Session(clean_db) as db:
        sess = db.scalars(select(DemoSession)).one()
        for inv in db.scalars(select(DemoInvite).where(DemoInvite.revoked_at.is_(None))):
            assert inv.expires_at >= sess.end_at


def test_observer_link_cannot_manage_the_booking(api) -> None:  # type: ignore[no-untyped-def]
    s, demo, key, visitor = _ready(api)
    slots = _slots(visitor, key)
    book(visitor, key, slots[0]["start_at"])
    sid = s["c"].get("/api/v1/demo-sessions", headers=s["h"]).json()["data"][0]["id"]
    r = s["c"].post(
        f"/api/v1/demo-sessions/{sid}/invites",
        headers=s["h"],
        json={"role": "observer", "label": "Colleague", "max_uses": 3},
    )
    assert r.status_code == 201, r.text
    obs = r.json()["data"]["join_url"].rsplit("/", 1)[1]
    r = visitor.post(f"/api/v1/public/demo-invites/{obs}/cancel")
    assert r.status_code == 404
    r = visitor.post(
        f"/api/v1/public/demo-invites/{obs}/reschedule", json={"start_at": slots[2]["start_at"]}
    )
    assert r.status_code == 404
    d = visitor.get(f"/api/v1/public/demo-invites/{obs}").json()["data"]
    assert d["can_manage_booking"] is False


def test_one_email_cannot_hold_many_future_bookings(api) -> None:  # type: ignore[no-untyped-def]
    s, demo, key, visitor = _ready(api)
    slots = _slots(visitor, key)
    for i in range(3):
        assert book(visitor, key, slots[i * 2]["start_at"], idem=f"idem-{i:04d}").status_code == 201
    r = book(visitor, key, slots[8]["start_at"], idem="idem-0099")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "TOO_MANY_BOOKINGS"


def test_many_visitors_can_book_in_one_hour(api) -> None:  # type: ignore[no-untyped-def]
    s, demo, key, visitor = _ready(api)
    slots = _slots(visitor, key)
    for i in range(11):
        r = book(
            visitor,
            key,
            slots[i * 2]["start_at"],
            idem=f"idem-{i:04d}",
            email=f"guest{i}@visitor.example.com",
        )
        assert r.status_code == 201, r.text


def test_slots_carry_day_and_time_labels(api) -> None:  # type: ignore[no-untyped-def]
    s, demo, key, visitor = _ready(api)
    slot = _slots(visitor, key)[0]
    start = datetime.fromisoformat(slot["start_at"])
    assert slot["time_label"][:5].count(":") == 1 and slot["time_label"][2] == ":"
    assert slot["time_label"].split(" ")[-1] in ("GMT", "BST")
    assert slot["day_label"].split(" ")[0] == start.strftime("%a")
