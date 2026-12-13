"""P10-06/07 the post-demo report: built once from the session's own record (events,
participants, usage), corrected by a person beside it, and sent to the CRM only on approval."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.crm import service as crm
from app.modules.crm.models import FollowUpTask, Lead
from app.modules.demos import sessions
from app.modules.demos.invites import iso
from app.modules.demos.metering import meter_session
from app.modules.demos.models import (
    TERMINAL_SESSION,
    DemoConfig,
    DemoEvent,
    DemoParticipant,
    DemoReport,
    DemoSession,
)
from app.modules.scheduling.models import Booking
from app.modules.usage import rates
from app.modules.usage.models import UsageEvent

OBJECTION_PHRASES = ("price", "cost", "expensive", "security", "integrat", "contract", "competitor")
OUTCOMES = ("interested", "follow_up", "not_qualified", "unknown")
ISSUE_EVENTS = ("browser.failed", "browser.blocked", "host.fallback", "host.paused")


def _sections(events: list[DemoEvent], end: datetime) -> list[dict[str, Any]]:
    shown = [e for e in events if e.event_type == "step.shown"]
    out = []
    for i, e in enumerate(shown):
        nxt = shown[i + 1].occurred_at if i + 1 < len(shown) else end
        out.append(
            {
                "index": e.data_redacted.get("index"),
                "title": e.data_redacted.get("title"),
                "shown_at": iso(e.occurred_at),
                "seconds": max(0, int((nxt - e.occurred_at).total_seconds())),
            }
        )
    return out


def _questions(events: list[DemoEvent]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for e in events:
        d = e.data_redacted
        if e.event_type == "question.asked":
            out.append(
                {
                    "text": str(d.get("text", "")),
                    "asked_at": iso(e.occurred_at),
                    "answer": None,
                    "sources": [],
                    "abstained": None,
                    "for_presenter": bool(d.get("for_presenter")),
                }
            )
        elif e.event_type == "answer.given":
            pending = [q for q in out if q["abstained"] is None and not q["for_presenter"]]
            match = [q for q in pending if q["text"] == d.get("question")] or pending[-1:]
            if match:
                q = match[-1]
                q.update(
                    answer=d.get("answer"),
                    sources=list(d.get("sources") or []),
                    abstained=bool(d.get("abstained")),
                )
    return out


def _outcome(status: str, attendees: int, qs: list[dict[str, Any]]) -> str:
    if attendees == 0 or status != "completed":
        return "unknown"
    abstained = sum(1 for q in qs if q["abstained"])
    answered = sum(1 for q in qs if q["abstained"] is False)
    if abstained > answered:
        return "unknown"
    return "follow_up" if qs else "unknown"


def _usage(db: Session, session: DemoSession) -> dict[str, Any]:
    rows = db.scalars(
        select(UsageEvent)
        .where(UsageEvent.tenant_id == session.tenant_id, UsageEvent.source_ref == str(session.id))
        .order_by(UsageEvent.occurred_at, UsageEvent.feature)
    ).all()
    lines: dict[str, dict[str, Any]] = {}
    for u in rows:
        line = lines.setdefault(
            u.feature,
            {
                "feature": u.feature,
                "quantity": 0,
                "unit": u.unit,
                "estimated_cost_minor": 0,
                "customer_charge_minor": 0,
                "provider": u.provider,
                "mode": u.mode,
            },
        )
        line["quantity"] += u.quantity
        line["estimated_cost_minor"] += u.estimated_cost_minor
        line["customer_charge_minor"] += u.customer_charge_minor
    return {
        "events": list(lines.values()),
        "estimated_cost_minor": sum(u.estimated_cost_minor for u in rows),
        "customer_charge_minor": sum(u.customer_charge_minor for u in rows),
        "currency": rates.CURRENCY,
        "rate_card_version": rates.RATE_CARD_VERSION,
        "provider_modes": sorted({u.mode for u in rows}),
    }


def generate(db: Session, session: DemoSession) -> dict[str, Any]:
    demo = db.get(DemoConfig, session.demo_config_id)
    name = demo.name if demo else "demo"
    events = list(
        db.scalars(
            select(DemoEvent).where(DemoEvent.session_id == session.id).order_by(DemoEvent.seq)
        )
    )
    people = list(
        db.scalars(select(DemoParticipant).where(DemoParticipant.session_id == session.id))
    )
    attendees = sum(1 for p in people if p.role == "attendee")
    end = session.ended_at or datetime.now(UTC)
    qs = _questions(events)
    sections = _sections(events, end)
    cited = [s for q in qs if q["abstained"] is False for s in q["sources"]]
    topics = list(dict.fromkeys([*cited, *[str(s["title"]) for s in sections if s["title"]]]))
    objections = [q for q in qs if any(p in q["text"].lower() for p in OBJECTION_PHRASES)]
    unanswered = [q for q in qs if q["abstained"] or q["for_presenter"]]
    duration = round((end - session.started_at).total_seconds() / 60) if session.started_at else 0
    outcome = _outcome(session.status, attendees, qs)
    due = end + timedelta(days=2)
    open_points = "; ".join(q["text"] for q in unanswered[:3])
    activity = f'Joined the demo "{name}" ({duration} min, {len(qs)} questions).' + (
        f" Open points: {open_points}" if open_points else ""
    )
    return {
        "status": session.status,
        "date": iso(session.start_at),
        "duration_minutes": duration,
        "participants": {
            "joined": len(people),
            "attendees": attendees,
            "observers": sum(1 for p in people if p.role == "observer"),
        },
        "sections": sections,
        "browser_actions": [
            {
                "action": e.data_redacted.get("action"),
                "label": e.data_redacted.get("label"),
                "at": iso(e.occurred_at),
            }
            for e in events
            if e.event_type == "browser.action"
        ],
        "questions": qs,
        "unanswered": unanswered,
        "topics": topics,
        "objections": objections,
        "outcome": outcome,
        "issues": [
            {"type": e.event_type, "at": iso(e.occurred_at), "detail": e.data_redacted}
            for e in events
            if e.event_type in ISSUE_EVENTS
        ]
        + (
            [{"type": "session.failed", "at": iso(end), "detail": {"reason": session.end_reason}}]
            if session.status == "failed"
            else []
        ),
        "usage": _usage(db, session),
        "crm": {
            "suggested_activity": activity,
            "suggested_task": {
                "title": f'Follow up on the "{name}" demo'
                + (" and answer the open points" if unanswered else ""),
                "due_at": iso(due),
            },
        },
    }


def build(db: Session, session: DemoSession) -> DemoReport:
    if session.status not in TERMINAL_SESSION:
        raise AppError("REPORT_NOT_READY", "The report is ready once the session has ended.", 409)
    existing = db.scalar(select(DemoReport).where(DemoReport.session_id == session.id))
    if existing is not None:
        return existing
    meter_session(db, session)  # sessions that ended before metering existed
    db.execute(
        insert(DemoReport)
        .values(
            id=uuid.uuid4(),
            tenant_id=session.tenant_id,
            session_id=session.id,
            generated_json=generate(db, session),
        )
        .on_conflict_do_nothing(constraint="uq_demo_reports_session")
    )
    report = db.scalar(select(DemoReport).where(DemoReport.session_id == session.id))
    assert report is not None
    return report


def out(r: DemoReport) -> dict[str, Any]:
    gen = dict(r.generated_json)
    gen["crm"] = {**gen.get("crm", {}), "approved": r.crm_approved_at is not None}
    return {
        "session_id": str(r.session_id),
        "report": gen,
        "edited": r.edited_json,
        "edited_by": str(r.edited_by) if r.edited_by else None,
        "edited_at": iso(r.edited_at) if r.edited_at else None,
        "crm_approved_at": iso(r.crm_approved_at) if r.crm_approved_at else None,
    }


def get(db: Session, tenant_id: uuid.UUID, session_id: uuid.UUID) -> DemoReport:
    return build(db, sessions.get_session(db, tenant_id, session_id))


def edit(
    db: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    changes: dict[str, Any],
) -> DemoReport:
    report = get(db, tenant_id, session_id)
    report.edited_json = {**(report.edited_json or {}), **changes}
    report.edited_by, report.edited_at = user_id, datetime.now(UTC)
    db.flush()
    return report


def booked_lead(db: Session, session: DemoSession) -> uuid.UUID | None:
    booking = db.scalar(select(Booking).where(Booking.session_id == session.id))
    if booking is None or booking.contact_id is None:
        return None
    return db.scalar(
        select(Lead.id).where(
            Lead.contact_id == booking.contact_id, Lead.tenant_id == session.tenant_id
        )
    )


def approve_crm(
    db: Session, tenant_id: uuid.UUID, user_id: uuid.UUID, session_id: uuid.UUID
) -> DemoReport:
    session = sessions.get_session(db, tenant_id, session_id)
    report = build(db, session)
    lead_id = booked_lead(db, session)
    if lead_id is None:
        raise AppError("NO_LEAD", "This demo was not booked by a known lead.", 409)
    won = db.scalar(
        update(DemoReport)
        .where(DemoReport.id == report.id, DemoReport.crm_approved_at.is_(None))
        .values(crm_approved_at=datetime.now(UTC), crm_approved_by=user_id)
        .returning(DemoReport.id)
    )
    if won is None:
        raise AppError("ALREADY_APPROVED", "This report was already sent to the CRM.", 409)
    edited = report.edited_json or {}
    suggested = report.generated_json["crm"]
    summary = str(edited.get("summary") or suggested["suggested_activity"])
    crm.record_activity(
        db,
        tenant_id,
        "lead",
        lead_id,
        "demo.completed",
        user_id,
        summary[:2000],
        ref_id=session.id,
        details={"outcome": edited.get("outcome") or report.generated_json["outcome"]},
    )
    due = edited.get("follow_up_due") or suggested["suggested_task"]["due_at"]
    db.add(
        FollowUpTask(
            tenant_id=tenant_id,
            lead_id=lead_id,
            title=suggested["suggested_task"]["title"],
            due_at=datetime.fromisoformat(str(due).replace("Z", "+00:00")),
            source_type="demo_session",
            source_ref=session.id,
            created_by=user_id,
        )
    )
    db.flush()
    db.refresh(report)
    return report


def lead_tasks(db: Session, tenant_id: uuid.UUID, lead_id: uuid.UUID) -> list[dict[str, Any]]:
    crm.require_lead(db, tenant_id, lead_id)
    rows = db.scalars(
        select(FollowUpTask)
        .where(FollowUpTask.tenant_id == tenant_id, FollowUpTask.lead_id == lead_id)
        .order_by(FollowUpTask.due_at)
    )
    return [
        {
            "id": str(t.id),
            "title": t.title,
            "due_at": iso(t.due_at),
            "status": t.status,
            "source_type": t.source_type,
            "source_ref": str(t.source_ref),
            "created_at": iso(t.created_at),
        }
        for t in rows
    ]
