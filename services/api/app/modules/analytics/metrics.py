"""P11-02 analytics read models (FR-AN-001/002, spec "Chart and analytics requirements").

Every metric is computed from source tables at request time and carries its own definition:
numerator, denominator, period, timezone, source, freshness, excluded states and whether it is
observed or estimated. A rate with no denominator has no value ("no data in period") rather than
a made-up 0 %. Revenue is never inferred from activity.
"""

import statistics
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import and_, distinct, func, select
from sqlalchemy.orm import Session

from app.modules.conversations.models import Conversation, Message
from app.modules.crm.models import Lead, PipelineStage
from app.modules.demos.invites import iso
from app.modules.demos.models import DemoEvent, DemoReport, DemoSession
from app.modules.scheduling.models import Booking
from app.modules.tenants.models import Tenant

NO_DATA = "no data in period"
PAST_STAGE_EXCLUDED = "Leads in Lost or Nurture"


@dataclass(frozen=True)
class Period:
    start: datetime
    end: datetime

    def out(self) -> dict[str, str | None]:
        return {"from": iso(self.start), "to": iso(self.end)}


def _metric(
    key: str,
    label: str,
    category: str,
    value: float | int | None,
    definition: str,
    source: str,
    period: Period | None,
    computed_at: datetime,
    unit: str = "count",
    numerator: int | None = None,
    denominator: int | None = None,
    excluded: str = "None",
    note: str | None = None,
    link: str | None = None,
) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "category": category,
        "value": value,
        "unit": unit,
        "numerator": numerator if numerator is not None else (value if unit == "count" else None),
        "denominator": denominator,
        "definition": definition,
        "period": period.out() if period else "all time (current state)",
        "timezone": "UTC",
        "source": source,
        "excluded": excluded,
        "kind": "observed",
        "computed_at": iso(computed_at),
        "note": note,
        "link": link,
    }


def _rate(num: int, den: int) -> tuple[float | None, str | None]:
    if den == 0:
        return None, NO_DATA
    return round(100.0 * num / den, 1), None


def _stage_order(db: Session, tenant_id: uuid.UUID, code: str) -> int | None:
    return db.scalar(
        select(PipelineStage.order_no).where(
            PipelineStage.tenant_id == tenant_id, PipelineStage.code == code
        )
    )


def _at_or_past(db: Session, tenant_id: uuid.UUID, code: str, cohort: Any) -> int:
    order = _stage_order(db, tenant_id, code)
    if order is None:
        return 0
    q = (
        select(func.count())
        .select_from(Lead)
        .join(PipelineStage, PipelineStage.id == Lead.stage_id)
        .where(
            Lead.tenant_id == tenant_id,
            cohort,
            PipelineStage.order_no >= order,
            PipelineStage.code.not_in(("lost", "nurture")),
        )
    )
    return int(db.scalar(q) or 0)


def _sent_out(tenant_id: uuid.UUID) -> Any:
    return (
        select(Conversation.lead_id)
        .join(Message, Message.conversation_id == Conversation.id)
        .where(
            Conversation.tenant_id == tenant_id,
            Message.direction == "out",
            Message.sent_at.is_not(None),
        )
    )


def _leads_with_message(
    db: Session, tenant_id: uuid.UUID, direction: str, cohort: Any, contacted_only: bool = False
) -> int:
    cond = [Message.direction == direction]
    if direction == "out":
        cond.append(Message.sent_at.is_not(None))
    if contacted_only:
        cohort = and_(cohort, Lead.id.in_(_sent_out(tenant_id)))
    q = (
        select(func.count(distinct(Lead.id)))
        .select_from(Lead)
        .join(
            Conversation, and_(Conversation.lead_id == Lead.id, Conversation.tenant_id == tenant_id)
        )
        .join(Message, and_(Message.conversation_id == Conversation.id, *cond))
        .where(Lead.tenant_id == tenant_id, cohort)
    )
    return int(db.scalar(q) or 0)


def sales_funnel(
    db: Session, tenant_id: uuid.UUID, p: Period, now: datetime
) -> list[dict[str, Any]]:
    cohort = and_(Lead.created_at >= p.start, Lead.created_at < p.end)
    created = int(
        db.scalar(select(func.count()).select_from(Lead).where(Lead.tenant_id == tenant_id, cohort))
        or 0
    )
    qualified = _at_or_past(db, tenant_id, "qualified", cohort)
    contacted = _leads_with_message(db, tenant_id, "out", cohort)
    # A reply counts only from a lead we contacted, so the reply rate can never pass 100 %.
    replied = _leads_with_message(db, tenant_id, "in", cohort, contacted_only=True)
    booked = int(
        db.scalar(
            select(func.count())
            .select_from(Booking)
            .where(
                Booking.tenant_id == tenant_id,
                Booking.status == "confirmed",
                Booking.created_at >= p.start,
                Booking.created_at < p.end,
            )
        )
        or 0
    )
    cohort_note = "Leads created in the period (the cohort)."
    q_rate, q_note = _rate(qualified, created)
    r_rate, r_note = _rate(replied, contacted)
    return [
        _metric(
            "leads_created",
            "Leads created",
            "funnel",
            created,
            "Leads added (imported, captured or created) in the period.",
            "leads",
            p,
            now,
            link="/leads",
        ),
        _metric(
            "leads_qualified",
            "Qualified or further",
            "funnel",
            qualified,
            f"{cohort_note} Counted when the lead's current stage is Qualified or a later "
            "stage. Current-stage snapshot, not stage history.",
            "leads, pipeline_stages",
            p,
            now,
            numerator=qualified,
            denominator=created,
            excluded=PAST_STAGE_EXCLUDED,
            link="/pipeline",
        ),
        _metric(
            "qualification_rate",
            "Qualification rate",
            "funnel",
            q_rate,
            "Qualified or further ÷ leads created.",
            "leads, pipeline_stages",
            p,
            now,
            unit="percent",
            numerator=qualified,
            denominator=created,
            excluded=PAST_STAGE_EXCLUDED,
            note=q_note,
        ),
        _metric(
            "leads_contacted",
            "Leads contacted",
            "activity",
            contacted,
            f"{cohort_note} Counted when at least one outbound message was sent "
            "(any channel, including SIMULATED channels).",
            "messages, conversations",
            p,
            now,
            excluded="Messages queued, blocked or not yet sent",
            link="/conversations",
        ),
        _metric(
            "leads_replied",
            "Leads who replied",
            "engagement",
            replied,
            f"{cohort_note} Counted when a lead we sent a message to wrote back at least once.",
            "messages, conversations",
            p,
            now,
            link="/conversations",
        ),
        _metric(
            "reply_rate",
            "Reply rate",
            "engagement",
            r_rate,
            "Leads who replied ÷ leads contacted.",
            "messages, conversations",
            p,
            now,
            unit="percent",
            numerator=replied,
            denominator=contacted,
            note=r_note,
        ),
        _metric(
            "demos_booked",
            "Demos booked",
            "funnel",
            booked,
            "Confirmed demo bookings made in the period.",
            "bookings",
            p,
            now,
            excluded="Cancelled bookings",
            link="/demos",
        ),
    ]


def _session_counts(db: Session, tenant_id: uuid.UUID, p: Period) -> dict[str, int]:
    rows = db.execute(
        select(DemoSession.status, func.count())
        .where(
            DemoSession.tenant_id == tenant_id,
            DemoSession.start_at >= p.start,
            DemoSession.start_at < p.end,
        )
        .group_by(DemoSession.status)
    )
    return {s: int(n) for s, n in rows}


def demos(db: Session, tenant_id: uuid.UUID, p: Period, now: datetime) -> list[dict[str, Any]]:
    in_period = and_(
        DemoSession.tenant_id == tenant_id,
        DemoSession.start_at >= p.start,
        DemoSession.start_at < p.end,
    )
    counts = _session_counts(db, tenant_id, p)
    total = sum(counts.values())
    done, no_show = counts.get("completed", 0), counts.get("no_show", 0)
    failed = counts.get("failed", 0)
    c_rate, c_note = _rate(done, done + no_show + failed)
    spans = [
        (e - s).total_seconds() / 60
        for s, e in db.execute(
            select(DemoSession.started_at, DemoSession.ended_at).where(
                in_period,
                DemoSession.status == "completed",
                DemoSession.started_at.is_not(None),
                DemoSession.ended_at.is_not(None),
            )
        )
        if s is not None and e is not None
    ]
    median = round(statistics.median(spans), 1) if spans else None
    flags = db.scalars(
        select(DemoEvent.data_redacted["abstained"].as_boolean())
        .join(DemoSession, DemoSession.id == DemoEvent.session_id)
        .where(in_period, DemoEvent.event_type == "answer.given")
    ).all()
    by_abstained = {False: sum(1 for f in flags if not f), True: sum(1 for f in flags if f)}
    given, abstained = by_abstained.get(False, 0), by_abstained.get(True, 0)
    a_rate, a_note = _rate(given, given + abstained)
    outcomes: dict[str, int] = {}
    corrected = 0
    for gen, edited in db.execute(
        select(DemoReport.generated_json, DemoReport.edited_json)
        .join(DemoSession, DemoSession.id == DemoReport.session_id)
        .where(in_period)
    ):
        final = (edited or {}).get("outcome") or gen.get("outcome") or "unknown"
        if edited and edited.get("outcome") and edited["outcome"] != gen.get("outcome"):
            corrected += 1
        outcomes[final] = outcomes.get(final, 0) + 1
    src = "demo_sessions"
    out = [
        _metric(
            "sessions_scheduled",
            "Demo sessions",
            "activity",
            total,
            "Demo sessions whose scheduled start is in the period, any status.",
            src,
            p,
            now,
            link="/demos",
        ),
        _metric(
            "sessions_completed",
            "Completed",
            "outcome",
            done,
            "Sessions that ended normally.",
            src,
            p,
            now,
        ),
        _metric(
            "sessions_no_show",
            "No-shows",
            "outcome",
            no_show,
            "Sessions where no guest joined.",
            src,
            p,
            now,
        ),
        _metric(
            "sessions_cancelled",
            "Cancelled",
            "activity",
            counts.get("cancelled", 0),
            "Sessions cancelled before they started.",
            src,
            p,
            now,
        ),
        _metric(
            "sessions_failed",
            "Failed",
            "outcome",
            failed,
            "Sessions that could not run (for example the room failed).",
            src,
            p,
            now,
        ),
        _metric(
            "completion_rate",
            "Demo completion rate",
            "outcome",
            c_rate,
            "Completed ÷ (completed + no-show + failed).",
            src,
            p,
            now,
            unit="percent",
            numerator=done,
            denominator=done + no_show + failed,
            excluded="Cancelled and not-yet-held sessions",
            note=c_note,
            link="/demos",
        ),
        _metric(
            "median_duration_minutes",
            "Median demo length",
            "engagement",
            median,
            "Median minutes from start to end of completed sessions.",
            src,
            p,
            now,
            unit="minutes",
            numerator=None,
            denominator=len(spans),
            note=None if spans else NO_DATA,
        ),
        _metric(
            "ai_answers_given",
            "AI answers",
            "activity",
            given,
            "Guest questions the AI host answered from approved knowledge.",
            "demo_events (answer.given)",
            p,
            now,
        ),
        _metric(
            "ai_abstained",
            "AI said it did not know",
            "activity",
            abstained,
            "Guest questions the AI host declined to answer for lack of approved evidence.",
            "demo_events (answer.given)",
            p,
            now,
        ),
        _metric(
            "answer_rate",
            "Answer rate",
            "engagement",
            a_rate,
            "AI answers ÷ (AI answers + abstentions).",
            "demo_events (answer.given)",
            p,
            now,
            unit="percent",
            numerator=given,
            denominator=given + abstained,
            excluded="Questions taken by a person",
            note=a_note,
        ),
        _metric(
            "reports_corrected",
            "Reports corrected by a person",
            "outcome",
            corrected,
            "Reports whose outcome the owner changed from the generated one.",
            "demo_reports",
            p,
            now,
        ),
    ]
    for code, label in (("interested", "Interested"), ("follow_up", "Needs a follow-up"),
                        ("not_qualified", "Not a fit"), ("unknown", "Not clear yet")):  # fmt: skip
        out.append(
            _metric(
                f"outcome_{code}",
                f"Outcome: {label}",
                "outcome",
                outcomes.get(code, 0),
                "Session reports with this outcome; the owner's correction replaces the "
                "generated outcome. Not a revenue outcome.",
                "demo_reports",
                p,
                now,
            )
        )
    return out


def overview(db: Session, tenant_id: uuid.UUID, p: Period, now: datetime) -> dict[str, Any]:
    total = int(
        db.scalar(select(func.count()).select_from(Lead).where(Lead.tenant_id == tenant_id)) or 0
    )
    qualified = _at_or_past(db, tenant_id, "qualified", Lead.id.is_not(None))
    d = {m["key"]: m for m in demos(db, tenant_id, p, now)}
    origin = db.scalar(select(Tenant.data_origin).where(Tenant.id == tenant_id)) or "user"
    return {
        "period": p.out(),
        "data_origin": origin,
        "metrics": [
            _metric(
                "leads_total",
                "Leads",
                "funnel",
                total,
                "All leads in the workspace now.",
                "leads",
                None,
                now,
                link="/leads",
            ),
            _metric(
                "leads_qualified",
                "Qualified",
                "funnel",
                qualified,
                "Leads whose current stage is Qualified or later.",
                "leads, pipeline_stages",
                None,
                now,
                excluded=PAST_STAGE_EXCLUDED,
                link="/pipeline",
            ),
            d["sessions_scheduled"],
            d["completion_rate"],
        ],
    }
