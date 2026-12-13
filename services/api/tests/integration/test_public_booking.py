"""P8-06 public booking: only free slots, idempotent, race-safe, visitor-managed, minimal data."""

import threading
from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoNotification, DemoSession
from app.modules.orchestration.models import Task
from app.modules.scheduling.models import Booking
from tests.demo_helpers import book, booking_link, demo_setup, open_all_week, published_demo


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _ready(api) -> tuple[dict[str, Any], str, Any]:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    open_all_week(s)
    key = booking_link(s, published_demo(s))
    return s, key, api()


def _slots(visitor: Any, key: str, tz: str = "Europe/Lisbon") -> dict[str, Any]:
    r = visitor.get(f"/api/v1/public/book/{key}", params={"tz": tz})
    assert r.status_code == 200, r.text
    return r.json()["data"]  # type: ignore[no-any-return]


def _count(engine: Engine, model: Any) -> int:
    with Session(engine) as db:
        return db.scalar(select(func.count()).select_from(model)) or 0


def test_page_shows_only_public_information(api) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    page = _slots(visitor, key)
    assert page["demo"]["name"] == "Product tour" and "AI" in page["disclosure"]
    assert page["recording"] is False and page["timezone"] == "Europe/Lisbon"
    assert page["slots"] and page["slots"][0]["label"].endswith(("WET", "WEST"))
    assert set(page) == {
        "business_name",
        "demo",
        "disclosure",
        "privacy_notice",
        "recording",
        "timezone",
        "slots",
    }


def test_booking_creates_session_invite_and_email(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    slot = _slots(visitor, key)["slots"][0]["start_at"]
    r = book(visitor, key, slot)
    assert r.status_code == 201, r.text
    out = r.json()["data"]
    assert out["join_url"].startswith("/join/") and out["session"]["start_at"] == slot
    assert out["session"]["timezone"] == "Europe/Lisbon"
    with Session(clean_db) as db:
        sess = db.scalars(select(DemoSession)).one()
        assert (sess.mode, sess.capacity, sess.status) == ("booking", 1, "scheduled")
        n = db.scalars(select(DemoNotification)).one()
        assert (n.kind, n.to_address) == ("confirm", "ana@visitor.example.com")
        assert db.scalar(select(Task.kind).where(Task.ref_id == n.id)) == "demo.email"
    assert slot not in [x["start_at"] for x in _slots(visitor, key)["slots"]]
    staff = s["c"].get("/api/v1/demo-sessions", headers=s["h"]).json()["data"]
    assert staff[0]["booking"]["attendee_name"] == "Ana Silva"


def test_replay_returns_same_booking(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    slot = _slots(visitor, key)["slots"][0]["start_at"]
    a = book(visitor, key, slot).json()["data"]
    r = book(visitor, key, slot)
    assert r.status_code == 200 and r.json()["data"]["booking_id"] == a["booking_id"]
    assert _count(clean_db, Booking) == 1 and _count(clean_db, DemoNotification) == 1
    r = book(visitor, key, slot, name="Someone else")
    assert r.status_code == 409 and r.json()["error"]["code"] == "IDEMPOTENCY_MISMATCH"


def test_concurrent_bookings_for_one_slot(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    slot = _slots(visitor, key)["slots"][0]["start_at"]
    codes: list[int] = []

    def go(i: int) -> None:
        codes.append(book(api(), key, slot, idem=f"race-{i:04d}").status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201, 409]
    assert _count(clean_db, Booking) == 1


def test_unoffered_slot_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    r = book(visitor, key, "2020-01-01T10:00:00+00:00")
    assert r.status_code == 422 and r.json()["error"]["code"] == "SLOT_NOT_OFFERED"
    r = book(visitor, key, "2099-01-01T10:17:00+00:00", idem="idem-0002")
    assert r.status_code == 422


def test_missing_idempotency_key_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    slot = _slots(visitor, key)["slots"][0]["start_at"]
    r = visitor.post(
        f"/api/v1/public/book/{key}",
        json={"start_at": slot, "name": "A", "email": "a@visitor.example.com", "timezone": "UTC"},
    )
    assert r.status_code == 422


def test_revoked_link_is_not_found(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    open_all_week(s)
    d = published_demo(s)
    key = booking_link(s, d)
    s["c"].delete(f"/api/v1/demos/{d['id']}/booking-link", headers=s["h"])
    visitor = api()
    assert visitor.get(f"/api/v1/public/book/{key}").status_code == 404
    assert visitor.get("/api/v1/public/book/nope").status_code == 404


def test_visitor_reschedules_and_cancels(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    slots = _slots(visitor, key)["slots"]
    out = book(visitor, key, slots[0]["start_at"]).json()["data"]
    token = out["join_url"].rsplit("/", 1)[1]
    r = visitor.post(
        f"/api/v1/public/demo-invites/{token}/reschedule", json={"start_at": slots[3]["start_at"]}
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["session"]["start_at"] == slots[3]["start_at"]
    assert slots[0]["start_at"] in [x["start_at"] for x in _slots(visitor, key)["slots"]]
    r = visitor.post(f"/api/v1/public/demo-invites/{token}/cancel")
    assert r.status_code == 200 and r.json()["data"]["status"] == "cancelled"
    with Session(clean_db) as db:
        kinds = sorted(db.scalars(select(DemoNotification.kind)).all())
    assert kinds == ["cancelled", "confirm", "rescheduled"]
    r = visitor.post(f"/api/v1/public/demo-invites/{token}/cancel")
    assert r.status_code == 404


def test_suppressed_visitor_gets_no_email(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.modules.conversations.suppression import SuppressionRecord, match_key

    s, key, visitor = _ready(api)
    with Session(clean_db) as db, db.begin():
        db.add(
            SuppressionRecord(
                tenant_id=__import__("uuid").UUID(s["tenant"]["id"]),
                subject_match_key=match_key("ana@visitor.example.com"),
                channel="all",
                reason="opt_out",
                source="api",
            )
        )
    slot = _slots(visitor, key)["slots"][0]["start_at"]
    assert book(visitor, key, slot).status_code == 201
    assert _count(clean_db, DemoNotification) == 0


def test_known_contact_gets_timeline_entry(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    email = s["lead"]["contact"]["email"]
    slot = _slots(visitor, key)["slots"][0]["start_at"]
    assert book(visitor, key, slot, email=email).status_code == 201
    tl = s["c"].get(f"/api/v1/leads/{s['lead']['id']}/timeline", headers=s["h"]).json()["data"]
    assert any(a["activity_type"] == "demo.booked" for a in tl)


def test_booked_invite_offers_reschedule_times(api) -> None:  # type: ignore[no-untyped-def]
    s, key, visitor = _ready(api)
    slots = _slots(visitor, key)["slots"]
    token = book(visitor, key, slots[0]["start_at"]).json()["data"]["join_url"].rsplit("/", 1)[1]
    d = visitor.get(f"/api/v1/public/demo-invites/{token}").json()["data"]
    assert d["can_manage_booking"] is True
    times = [x["start_at"] for x in d["reschedule_slots"]]
    assert slots[0]["start_at"] in times  # its own time stays available to itself
    assert d["reschedule_slots"][0]["label"].endswith(("WET", "WEST"))
