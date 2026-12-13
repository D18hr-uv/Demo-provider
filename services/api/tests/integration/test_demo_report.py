"""P10-06/07 post-demo report, owner correction, CRM approval, follow-up task, usage."""

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.crm.models import Activity, FollowUpTask
from app.modules.demos import lifecycle, scheduler
from app.modules.demos.models import DemoParticipant, DemoReport, DemoSession
from app.modules.usage.models import UsageEvent
from tests.demo_helpers import book, booking_link, demo_setup, open_all_week, published_demo


def _booked(api, clean_db: Engine, email: str = "known@x.test") -> tuple[dict[str, Any], str]:  # type: ignore[no-untyped-def]
    s = demo_setup(api, email=email)
    open_all_week(s)
    key = booking_link(s, published_demo(s))
    visitor = api()
    slot = visitor.get(f"/api/v1/public/book/{key}").json()["data"]["slots"][0]["start_at"]
    r = book(
        visitor, key, slot, email=s["lead"]["contact"]["email"], idem=f"k-{uuid.uuid4().hex[:8]}"
    )
    assert r.status_code == 201, r.text
    with Session(clean_db) as db:
        sid = db.scalar(
            select(DemoSession.id).where(DemoSession.tenant_id == uuid.UUID(s["tenant"]["id"]))
        )
    return s, str(sid)


def _run(clean_db: Engine, sid: str) -> None:
    """A 30-minute demo: two steps, three browser actions, three questions (one abstained,
    one a price objection), one question while a person presented."""
    with Session(clean_db) as db, db.begin():
        sess = db.get(DemoSession, uuid.UUID(sid))
        assert sess is not None
        t0 = sess.start_at
        sess.status, sess.started_at = "live", t0
        for role, name in (("attendee", "Ana"), ("attendee", "Ben"), ("observer", "Sam")):
            db.add(
                DemoParticipant(
                    tenant_id=sess.tenant_id,
                    session_id=sess.id,
                    token_hash=uuid.uuid4().hex,
                    display_name=name,
                    role=role,
                    joined_at=t0,
                    left_at=t0 + timedelta(minutes=30),
                )
            )

        def ev(minute: int, kind: str, data: dict[str, Any], actor: str = "ai-host") -> None:
            lifecycle.event(db, sess, kind, actor, data, now=t0 + timedelta(minutes=minute))

        ev(1, "step.shown", {"index": 0, "title": "Welcome", "kind": "welcome"})
        ev(3, "step.shown", {"index": 1, "title": "Approvals", "kind": "section"})
        for i, label in enumerate(("Approvals", "request AP-1001", "the status")):
            ev(
                4 + i,
                "browser.action",
                {"action": "open", "label": label, "shot_id": str(uuid.uuid4())},
            )
        ev(
            10,
            "question.asked",
            {"by": "guest-1", "text": "How much does it cost per seat?"},
            "guest",
        )
        ev(
            10,
            "answer.given",
            {
                "abstained": False,
                "sources": ["Pricing FAQ"],
                "question": "How much does it cost per seat?",
                "answer": "Plans start at 499 per seat.",
            },
        )
        ev(12, "question.asked", {"by": "guest-2", "text": "Does it work offline?"}, "guest")
        ev(
            12,
            "answer.given",
            {
                "abstained": True,
                "sources": [],
                "question": "Does it work offline?",
                "answer": "I don't know.",
            },
        )
        ev(14, "question.asked", {"by": "guest-1", "text": "Who approves requests?"}, "guest")
        ev(
            14,
            "answer.given",
            {
                "abstained": False,
                "sources": ["Approvals guide"],
                "question": "Who approves requests?",
                "answer": "Managers approve.",
            },
        )
        ev(
            16,
            "question.asked",
            {"by": "guest-2", "text": "Can we see the security report?", "for_presenter": True},
            "guest",
        )
        lifecycle.transition(
            db, sess, "completed", "scheduler", "SCHEDULED_END", now=t0 + timedelta(minutes=30)
        )


def _report(s: dict[str, Any], sid: str) -> Any:
    return s["c"].get(f"/api/v1/demo-sessions/{sid}/report", headers=s["h"])


def test_no_show_report_says_nobody_joined(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    with Session(clean_db) as db:
        start = db.get(DemoSession, uuid.UUID(sid)).start_at  # type: ignore[union-attr]
    scheduler.tick(clean_db, start + timedelta(hours=1))
    r = _report(s, sid)
    assert r.status_code == 200, r.text
    rep = r.json()["data"]["report"]
    assert rep["status"] == "no_show"
    assert rep["participants"]["joined"] == 0
    assert rep["outcome"] == "unknown"


def test_report_not_ready_before_the_session_ends(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    r = _report(s, sid)
    assert r.status_code == 409 and r.json()["error"]["code"] == "REPORT_NOT_READY"


def test_completed_session_report(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    _run(clean_db, sid)
    rep = _report(s, sid).json()["data"]["report"]
    assert rep["status"] == "completed" and rep["duration_minutes"] == 30
    assert rep["participants"] == {"joined": 3, "attendees": 2, "observers": 1}
    assert [x["title"] for x in rep["sections"]] == ["Welcome", "Approvals"]
    assert rep["sections"][0]["seconds"] == 120
    assert len(rep["browser_actions"]) == 3
    assert len(rep["questions"]) == 4
    assert [q["text"] for q in rep["unanswered"]] == [
        "Does it work offline?",
        "Can we see the security report?",
    ]
    assert [q["text"] for q in rep["objections"]] == [
        "How much does it cost per seat?",
        "Can we see the security report?",
    ]
    assert set(rep["topics"]) >= {"Pricing FAQ", "Approvals guide", "Approvals"}
    assert rep["outcome"] == "follow_up"
    u = rep["usage"]
    assert u["currency"] == "INR"
    feats = {e["feature"]: e["quantity"] for e in u["events"]}
    assert feats["demo.session"] == 1
    assert feats["meeting.participant_minutes"] == 90
    assert feats["ai.answer"] == 2
    assert u["customer_charge_minor"] == 5000 + 90 * 100 + 2 * 200
    assert u["estimated_cost_minor"] == 0  # local providers cost nothing
    assert rep["crm"]["approved"] is False
    assert rep["crm"]["suggested_task"]["title"]


def test_building_twice_keeps_one_report_and_usage_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    _run(clean_db, sid)
    _report(s, sid)
    _report(s, sid)
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(DemoReport)) == 1
        rows = db.scalars(select(UsageEvent.feature).where(UsageEvent.source_ref == sid)).all()
    assert sorted(rows) == ["ai.answer", "demo.session", "meeting.participant_minutes"]


def test_owner_correction_is_kept_beside_the_generated_report(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    _run(clean_db, sid)
    r = s["c"].patch(
        f"/api/v1/demo-sessions/{sid}/report",
        headers=s["h"],
        json={"outcome": "interested", "summary": "Keen on approvals."},
    )
    assert r.status_code == 200, r.text
    data = _report(s, sid).json()["data"]
    assert data["report"]["outcome"] == "follow_up"  # generated stays as generated
    assert data["edited"]["outcome"] == "interested"
    assert data["edited_by"] and data["edited_at"]
    bad = s["c"].patch(
        f"/api/v1/demo-sessions/{sid}/report", headers=s["h"], json={"outcome": "great"}
    )
    assert bad.status_code == 422


def test_approve_crm_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    _run(clean_db, sid)
    url = f"/api/v1/demo-sessions/{sid}/report/approve-crm"
    r = s["c"].post(url, headers=s["h"])
    assert r.status_code == 200, r.text
    assert s["c"].post(url, headers=s["h"]).status_code == 409
    lead = s["lead"]["id"]
    with Session(clean_db) as db:
        acts = db.scalars(select(Activity).where(Activity.activity_type == "demo.completed")).all()
        tasks = db.scalars(select(FollowUpTask)).all()
    assert len(acts) == 1 and str(acts[0].entity_id) == lead
    assert len(tasks) == 1 and str(tasks[0].lead_id) == lead
    t = s["c"].get(f"/api/v1/leads/{lead}/tasks", headers=s["h"]).json()["data"]
    assert len(t) == 1 and t[0]["source_ref"] == sid
    assert _report(s, sid).json()["data"]["report"]["crm"]["approved"] is True


def test_other_tenant_gets_404(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sid = _booked(api, clean_db)
    _run(clean_db, sid)
    other = demo_setup(api, email="other@x.test")
    assert _report(other, sid).status_code == 404
    assert (
        other["c"]
        .post(f"/api/v1/demo-sessions/{sid}/report/approve-crm", headers=other["h"])
        .status_code
        == 404
    )
    assert (
        other["c"].get(f"/api/v1/leads/{s['lead']['id']}/tasks", headers=other["h"]).status_code
        == 404
    )


def test_usage_lines_are_summed_per_feature(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.modules.usage import service as usage

    s, sid = _booked(api, clean_db)
    with Session(clean_db) as db, db.begin():
        tid = db.get(DemoSession, uuid.UUID(sid)).tenant_id  # type: ignore[union-attr]
        for i in range(4):
            usage.record(
                db,
                tid,
                "browser.action",
                "local-browser",
                "LOCAL",
                "action",
                1,
                f"browser:{sid}:1:{i}",
                source_ref=sid,
            )
    _run(clean_db, sid)
    events = _report(s, sid).json()["data"]["report"]["usage"]["events"]
    features = [e["feature"] for e in events]
    assert len(features) == len(set(features))
    line = next(e for e in events if e["feature"] == "browser.action")
    assert line["quantity"] == 4 and line["customer_charge_minor"] == 4 * 50
