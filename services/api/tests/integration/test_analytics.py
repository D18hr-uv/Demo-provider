"""P11-02 funnel and demo analytics (FR-AN-001/002, spec "Chart and analytics requirements"):
every metric states numerator, denominator, period, timezone, source, freshness, excluded states
and observed/estimated; tenant scoped; an empty period gives no value, never a fake 0 %."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.modules.conversations.models import Conversation, Message
from app.modules.crm.models import Lead, PipelineStage
from app.modules.demos.models import DemoEvent, DemoReport
from tests.conftest import add_member, register
from tests.conversation_helpers import queue_message
from tests.demo_helpers import approved_source, demo_setup, published_demo, schedule
from tests.meeting_helpers import set_session, soon
from tests.orchestration_helpers import LEAD, setup

FIELDS = {
    "key", "label", "category", "value", "unit", "numerator", "denominator", "definition",
    "period", "timezone", "source", "excluded", "kind", "computed_at", "note",
}  # fmt: skip


def _period() -> str:
    now = datetime.now(UTC)
    a, b = (now - timedelta(days=1)).isoformat(), (now + timedelta(days=30)).isoformat()
    return f"from={a.replace('+', '%2B')}&to={b.replace('+', '%2B')}"


def _lead(s: dict[str, Any], n: int) -> str:
    body = {**LEAD, "business_id": s["business"]["id"], "email": f"p{n}@lead{n}.example",
            "full_name": f"Person {n}", "company_domain": f"lead{n}.example"}  # fmt: skip
    r = s["c"].post("/api/v1/leads", headers=s["h"], json=body)
    assert r.status_code == 201, r.text
    return r.json()["data"]["id"]  # type: ignore[no-any-return]


def _stage(engine: Engine, s: dict[str, Any], lead_id: str, code: str) -> None:
    tid = uuid.UUID(s["tenant"]["id"])
    with Session(engine) as db, db.begin():
        stage = db.scalar(
            select(PipelineStage.id).where(
                PipelineStage.tenant_id == tid, PipelineStage.code == code
            )
        )
        db.execute(update(Lead).where(Lead.id == uuid.UUID(lead_id)).values(stage_id=stage))


def _by_key(d: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {m["key"]: m for m in d["metrics"]}


def _funnel_data(api, engine: Engine) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    s = setup(api)
    q, c, lost = _lead(s, 2), _lead(s, 3), _lead(s, 4)
    _stage(engine, s, q, "qualified")
    _stage(engine, s, c, "contacted")
    _stage(engine, s, lost, "lost")
    ids = queue_message(engine, s)  # first lead: one outbound email, sent, then a reply
    with Session(engine) as db, db.begin():
        db.execute(
            update(Message)
            .where(Message.id == ids["message"])
            .values(status="submitted", sent_at=datetime.now(UTC))
        )
        db.add(
            Message(
                tenant_id=uuid.UUID(s["tenant"]["id"]),
                conversation_id=ids["conversation"],
                direction="in",
                sender_type="contact",
                body="Tell me more",
                status="received",
                provider_mode="LOCAL",
            )
        )
    other = setup(api, email="x@x.test")  # another tenant: never counted
    _stage(engine, other, other["lead"]["id"], "qualified")
    return s


def test_funnel_counts_with_definitions(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = _funnel_data(api, clean_db)
    r = s["c"].get(f"/api/v1/analytics/sales-funnel?{_period()}", headers=s["h"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    m = _by_key(d)
    assert m["leads_created"]["value"] == 4
    assert m["leads_qualified"]["value"] == 2  # qualified + contacted; lost is excluded
    assert m["leads_qualified"]["numerator"] == 2 and m["leads_qualified"]["denominator"] == 4
    assert "lost" in m["leads_qualified"]["excluded"].lower()
    assert m["leads_contacted"]["value"] == 1
    assert m["leads_replied"]["value"] == 1
    assert m["reply_rate"]["value"] == 100.0 and m["reply_rate"]["unit"] == "percent"
    assert (m["reply_rate"]["numerator"], m["reply_rate"]["denominator"]) == (1, 1)
    for metric in d["metrics"]:
        assert FIELDS <= set(metric), metric["key"]
        assert metric["timezone"] == "UTC" and metric["kind"] == "observed"
        assert metric["source"] and metric["definition"]
    cats = {x["category"] for x in d["metrics"]}
    assert {"funnel", "activity", "engagement"} <= cats


def test_empty_period_has_no_value_not_zero_percent(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    old = "from=2020-01-01T00:00:00Z&to=2020-02-01T00:00:00Z"
    for path in ("sales-funnel", "demos"):
        r = s["c"].get(f"/api/v1/analytics/{path}?{old}", headers=s["h"])
        assert r.status_code == 200, r.text
        for metric in r.json()["data"]["metrics"]:
            if metric["unit"] == "percent":
                assert metric["value"] is None and metric["note"] == "no data in period"
            elif metric["unit"] == "count":
                assert metric["value"] == 0


def test_demo_metrics(api, clean_db: Engine, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    approved_source(s)
    demo = published_demo(s)
    ids = []
    for minutes in (10, 50, 90, 130):
        r = schedule(s, demo, soon(minutes))
        assert r.status_code == 201, r.text
        ids.append(r.json()["data"]["session"]["id"])
    now = datetime.now(UTC)
    set_session(
        clean_db, ids[0], status="completed", started_at=now, ended_at=now + timedelta(minutes=20)
    )
    set_session(
        clean_db, ids[1], status="completed", started_at=now, ended_at=now + timedelta(minutes=30)
    )
    set_session(clean_db, ids[2], status="no_show")
    set_session(clean_db, ids[3], status="cancelled")
    tid = uuid.UUID(s["tenant"]["id"])
    with Session(clean_db) as db, db.begin():
        for abstained in (False, False, True):
            db.add(DemoEvent(tenant_id=tid, session_id=uuid.UUID(ids[0]), event_type="answer.given",
                             data_redacted={"abstained": abstained}))  # fmt: skip
        db.add(DemoReport(tenant_id=tid, session_id=uuid.UUID(ids[0]),
                          generated_json={"outcome": "follow_up"},
                          edited_json={"outcome": "interested"}))  # fmt: skip
        db.add(DemoReport(tenant_id=tid, session_id=uuid.UUID(ids[1]),
                          generated_json={"outcome": "follow_up"}))  # fmt: skip
    r = s["c"].get(f"/api/v1/analytics/demos?{_period()}", headers=s["h"])
    assert r.status_code == 200, r.text
    m = _by_key(r.json()["data"])
    assert m["sessions_scheduled"]["value"] == 4
    assert m["sessions_completed"]["value"] == 2 and m["sessions_no_show"]["value"] == 1
    assert m["completion_rate"]["numerator"] == 2 and m["completion_rate"]["denominator"] == 3
    assert "cancelled" in m["completion_rate"]["excluded"].lower()
    assert m["median_duration_minutes"]["value"] == 25.0
    assert m["ai_answers_given"]["value"] == 2 and m["ai_abstained"]["value"] == 1
    assert m["outcome_follow_up"]["value"] == 1  # final outcome: the owner's correction wins
    assert m["outcome_interested"]["value"] == 1
    assert m["reports_corrected"]["value"] == 1
    assert m["outcome_interested"]["category"] == "outcome"


def test_overview_kpis_and_permissions(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = _funnel_data(api, clean_db)
    r = s["c"].get("/api/v1/analytics/overview", headers=s["h"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    keys = [x["key"] for x in d["metrics"]]
    assert keys == ["leads_total", "leads_qualified", "sessions_scheduled", "completion_rate"]
    assert all(x["link"] for x in d["metrics"])
    assert d["data_origin"] in ("user", "synthetic_seed")
    analyst = api()
    u = register(analyst, "a@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "analyst")
    assert analyst.get("/api/v1/analytics/overview", headers=s["h"]).status_code == 200
    member = api()
    u = register(member, "m@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_member")
    for p in ("overview", "sales-funnel", "demos"):
        assert member.get(f"/api/v1/analytics/{p}", headers=s["h"]).status_code == 403


def test_reply_rate_counts_only_replies_from_contacted_leads(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    # P11 review: a lead that wrote in (website chat) without being contacted is not a "reply".
    s = _funnel_data(api, clean_db)
    tenant = uuid.UUID(s["tenant"]["id"])
    with Session(clean_db) as db, db.begin():
        lead = db.scalars(
            select(Lead).where(Lead.tenant_id == tenant).order_by(Lead.created_at.desc())
        ).first()
        assert lead is not None
        conv = Conversation(
            tenant_id=tenant, lead_id=lead.id, channel="webchat", reply_token=uuid.uuid4().hex
        )
        db.add(conv)
        db.flush()
        db.add(
            Message(
                tenant_id=tenant,
                conversation_id=conv.id,
                direction="in",
                sender_type="contact",
                body="Hi, is there a price list?",
                status="received",
                provider_mode="LOCAL",
            )
        )
    r = s["c"].get(f"/api/v1/analytics/sales-funnel?{_period()}", headers=s["h"])
    m = _by_key(r.json()["data"])
    assert m["leads_contacted"]["value"] == 1
    assert m["leads_replied"]["value"] == 1
    assert (m["reply_rate"]["numerator"], m["reply_rate"]["denominator"]) == (1, 1)
    assert m["reply_rate"]["value"] == 100.0
