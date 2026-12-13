"""P8-07 scheduler: each transition and reminder happens exactly once, at its time; no-shows
reach the CRM; booking emails reach Mailpit once even after a dropped connection."""

import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.adapters.channels import AdapterError, OutboundMessage, ProviderResult
from app.modules.demos import emails, scheduler
from app.modules.demos.models import DemoEvent, DemoNotification, DemoSession
from tests.demo_helpers import (
    book,
    booking_link,
    demo_setup,
    open_all_week,
    published_demo,
    schedule,
)


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _session(engine: Engine, session_id: str) -> DemoSession:
    with Session(engine) as db:
        s = db.get(DemoSession, uuid.UUID(session_id))
        assert s is not None
        return s


def _shared(api, days: int = 3) -> tuple[dict[str, Any], dict[str, Any]]:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    start = (datetime.now(UTC) + timedelta(days=days)).replace(microsecond=0)
    out = schedule(s, published_demo(s), start.isoformat()).json()["data"]
    return s, out


def _events(engine: Engine, kind: str) -> int:
    with Session(engine) as db:
        return (
            db.scalar(
                select(func.count()).select_from(DemoEvent).where(DemoEvent.event_type == kind)
            )
            or 0
        )


def test_lifecycle_moves_at_the_right_times(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, out = _shared(api)
    sid = out["session"]["id"]
    start = _session(clean_db, sid).start_at
    scheduler.tick(clean_db, start - timedelta(minutes=30))
    assert _session(clean_db, sid).status == "scheduled"
    scheduler.tick(clean_db, start - timedelta(minutes=14))
    assert _session(clean_db, sid).status == "preparing"
    scheduler.tick(clean_db, start - timedelta(minutes=10))
    assert _session(clean_db, sid).status == "waiting"
    scheduler.tick(clean_db, start + timedelta(minutes=11))
    got = _session(clean_db, sid)
    assert (got.status, got.end_reason) == ("no_show", "NOBODY_JOINED")


def test_late_worker_catches_up_in_one_tick(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, out = _shared(api)
    sid = out["session"]["id"]
    start = _session(clean_db, sid).start_at
    scheduler.tick(clean_db, start + timedelta(hours=2))
    assert _session(clean_db, sid).status == "no_show"
    kinds = [
        e["event_type"]
        for e in s["c"].get(f"/api/v1/demo-sessions/{sid}/events", headers=s["h"]).json()["data"]
    ]
    assert kinds == ["session.scheduled", "session.preparing", "session.waiting", "session.no_show"]


def test_guest_joined_but_no_host_fails_at_end(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, out = _shared(api)
    sid = out["session"]["id"]
    start = _session(clean_db, sid).start_at
    scheduler.tick(clean_db, start - timedelta(minutes=5))
    with Session(clean_db) as db, db.begin():
        from app.modules.demos.models import DemoParticipant

        db.add(
            DemoParticipant(
                tenant_id=uuid.UUID(s["tenant"]["id"]),
                session_id=uuid.UUID(sid),
                token_hash=uuid.uuid4().hex,
                display_name="G",
                role="attendee",
            )
        )
    scheduler.tick(clean_db, start + timedelta(minutes=20))
    assert _session(clean_db, sid).status == "waiting"
    scheduler.tick(clean_db, start + timedelta(minutes=31))
    got = _session(clean_db, sid)
    assert (got.status, got.end_reason) == ("failed", "HOST_NOT_AVAILABLE")


def test_two_workers_tick_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, out = _shared(api)
    start = _session(clean_db, out["session"]["id"]).start_at
    barrier = threading.Barrier(2)

    def go() -> None:
        barrier.wait()
        scheduler.tick(clean_db, start - timedelta(minutes=12))

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert _events(clean_db, "session.preparing") == 1


def test_cancelled_session_is_left_alone(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, out = _shared(api)
    sid = out["session"]["id"]
    s["c"].post(f"/api/v1/demo-sessions/{sid}/cancel", headers=s["h"], json={})
    scheduler.tick(clean_db, datetime.now(UTC) + timedelta(days=10))
    assert _session(clean_db, sid).status == "cancelled"


def _booked(api, clean_db: Engine, email: str | None = None) -> tuple[dict[str, Any], str]:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    open_all_week(s, min_notice_minutes=60 * 48)
    key = booking_link(s, published_demo(s))
    visitor = api()
    slot = visitor.get(f"/api/v1/public/book/{key}").json()["data"]["slots"][0]["start_at"]
    kw = {"email": email} if email else {}
    r = book(visitor, key, slot, **kw)
    assert r.status_code == 201, r.text
    with Session(clean_db) as db:
        sid = db.scalars(select(DemoSession.id)).one()
    return s, str(sid)


def test_reminder_once_24h_before(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    start = _session(clean_db, sid).start_at
    scheduler.tick(clean_db, start - timedelta(hours=25))
    barrier = threading.Barrier(2)

    def go() -> None:
        barrier.wait()
        scheduler.tick(clean_db, start - timedelta(hours=23))

    threads = [threading.Thread(target=go) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with Session(clean_db) as db:
        kinds = sorted(db.scalars(select(DemoNotification.kind)).all())
    assert kinds == ["confirm", "reminder"]


def test_no_show_reaches_the_crm(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked_known(api, clean_db)
    start = _session(clean_db, sid).start_at
    scheduler.tick(clean_db, start + timedelta(hours=1))
    tl = s["c"].get(f"/api/v1/leads/{s['lead']['id']}/timeline", headers=s["h"]).json()["data"]
    assert any(a["activity_type"] == "demo.no_show" for a in tl)


def _booked_known(api, clean_db: Engine) -> tuple[dict[str, Any], str]:  # type: ignore[no-untyped-def]
    s = demo_setup(api, email="known@x.test")
    open_all_week(s)
    key = booking_link(s, published_demo(s))
    visitor = api()
    slot = visitor.get(f"/api/v1/public/book/{key}").json()["data"]["slots"][0]["start_at"]
    r = book(visitor, key, slot, email=s["lead"]["contact"]["email"], idem="known-0001")
    assert r.status_code == 201, r.text
    with Session(clean_db) as db:
        sid = db.scalar(
            select(DemoSession.id).where(DemoSession.tenant_id == uuid.UUID(s["tenant"]["id"]))
        )
    return s, str(sid)


class Flaky:
    mode = "LOCAL"

    def __init__(self) -> None:
        self.sent: list[OutboundMessage] = []
        self.drop = True

    def send(self, msg: OutboundMessage) -> ProviderResult:
        self.sent.append(msg)
        if self.drop:
            raise AdapterError("timeout after DATA")
        return ProviderResult("submitted", msg.message_id)

    def find(self, message_id: str) -> bool:
        return any(m.message_id == message_id for m in self.sent)


def test_email_sent_once_after_dropped_connection(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    with Session(clean_db) as db:
        nid = db.scalars(select(DemoNotification.id)).one()
    fake = Flaky()
    with pytest.raises(AdapterError):
        emails.dispatch(clean_db, nid, lambda ch: fake)
    fake.drop = False
    assert emails.dispatch(clean_db, nid, lambda ch: fake) == "sent"
    assert emails.dispatch(clean_db, nid, lambda ch: fake) == "sent"
    assert len(fake.sent) == 1
    body = fake.sent[0].body
    assert "/join/" in body and "UTC" in body and "AI assistant" in body
    assert fake.sent[0].to == "ana@visitor.example.com"


def test_email_skipped_after_opt_out(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.modules.conversations.suppression import SuppressionRecord, match_key

    s, sid = _booked(api, clean_db)
    with Session(clean_db) as db, db.begin():
        db.add(
            SuppressionRecord(
                tenant_id=uuid.UUID(s["tenant"]["id"]),
                subject_match_key=match_key("ana@visitor.example.com"),
                channel="all",
                reason="opt_out",
                source="api",
            )
        )
        nid = db.scalars(select(DemoNotification.id)).one()
    fake = Flaky()
    assert emails.dispatch(clean_db, nid, lambda ch: fake) == "skipped"
    assert fake.sent == []


def test_worker_delivers_booking_email_to_mailpit(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.core.config import get_settings
    from app.modules.demos.emails import message_id
    from app.modules.orchestration.worker import run_pending

    s, sid = _booked(api, clean_db, email=f"guest-{uuid.uuid4().hex[:8]}@visitor.example.com")
    run_pending(clean_db)
    with Session(clean_db) as db:
        n = db.scalars(select(DemoNotification)).one()
    assert n.status == "sent" and n.provider_ref == message_id(n.id)
    from app.adapters.channels import SmtpEmailAdapter

    st = get_settings()
    assert SmtpEmailAdapter(st.smtp_host, st.smtp_port, st.mailpit_api_url).find(message_id(n.id))
