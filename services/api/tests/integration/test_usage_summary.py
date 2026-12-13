"""P11-01 usage/cost dashboard API: period summary and the versioned rate card (FR-BILL-003,
FR-AN-002, spec "Cost charts must disclose provider estimate vs invoice-reconciled actual")."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app.modules.usage import rates, service
from tests.conftest import add_member, register
from tests.orchestration_helpers import setup

DEC = datetime(2026, 12, 10, 12, tzinfo=UTC)
NOV = datetime(2026, 11, 20, 12, tzinfo=UTC)


def _record(engine: Engine, tenant: str, feature: str, qty: int, key: str, at: datetime) -> None:
    unit = rates.RATES[feature][0]
    with Session(engine) as db, db.begin():
        service.record(
            db, uuid.UUID(tenant), feature, "local", "LOCAL_REAL", unit, qty, key, now=at
        )


def test_summary_sums_the_tenant_period_by_feature(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    other = setup(api, email="x@x.test")
    t = s["tenant"]["id"]
    _record(clean_db, t, "ai.answer", 1, "a1", DEC)
    _record(clean_db, t, "ai.answer", 1, "a2", DEC)
    _record(clean_db, t, "meeting.participant_minutes", 30, "m1", DEC)
    _record(clean_db, t, "ai.answer", 1, "old", NOV)  # outside the period
    _record(clean_db, other["tenant"]["id"], "ai.answer", 5, "a1", DEC)  # another tenant

    r = s["c"].get(
        "/api/v1/usage/summary?from=2026-12-01T00:00:00Z&to=2027-01-01T00:00:00Z", headers=s["h"]
    )
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["currency"] == "INR" and d["rate_card_version"] == rates.RATE_CARD_VERSION
    assert d["period"]["timezone"] == "UTC"
    assert "not invoice-reconciled" in d["cost_basis"]
    rows = {x["feature"]: x for x in d["rows"]}
    assert set(rows) == {"ai.answer", "meeting.participant_minutes"}
    assert rows["ai.answer"]["quantity"] == 2 and rows["ai.answer"]["mode"] == "LOCAL_REAL"
    assert rows["ai.answer"]["customer_charge_minor"] == rates.price("ai.answer", 2)[1]
    assert d["totals"]["customer_charge_minor"] == (
        rates.price("ai.answer", 2)[1] + rates.price("meeting.participant_minutes", 30)[1]
    )
    assert d["computed_at"]


def test_summary_defaults_to_the_current_month_and_checks_the_period(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    r = s["c"].get("/api/v1/usage/summary", headers=s["h"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["rows"] == [] and d["totals"]["customer_charge_minor"] == 0
    assert "-01T00:00:00" in d["period"]["from"]
    bad = "/api/v1/usage/summary?from=2026-12-02T00:00:00Z&to=2026-12-01T00:00:00Z"
    assert s["c"].get(bad, headers=s["h"]).status_code == 422


def test_rate_card_lists_every_rate(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    r = s["c"].get("/api/v1/usage/rate-card", headers=s["h"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["version"] == rates.RATE_CARD_VERSION and d["currency"] == "INR"
    assert {x["feature"] for x in d["rates"]} == set(rates.RATES)
    row = next(x for x in d["rates"] if x["feature"] == "ai.answer")
    assert (row["unit"], row["cost_minor"], row["charge_minor"]) == (
        "answer",
        *rates.RATES["ai.answer"][1:],
    )


def test_summary_needs_usage_read(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    member = api()
    u = register(member, "m@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_member")
    for path in ("/api/v1/usage/summary", "/api/v1/usage/rate-card"):
        assert member.get(path, headers=s["h"]).status_code == 403
