"""P10-08 usage ledger (FR-BILL-001, NFR-COST-001): append-only, idempotent, priced from a
versioned prototype rate card, tenant scoped."""

import threading
import uuid

from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.usage import rates, service
from app.modules.usage.models import UsageEvent
from tests.conftest import add_member, register
from tests.orchestration_helpers import setup


def _tenant(s) -> uuid.UUID:  # type: ignore[no-untyped-def]
    return uuid.UUID(s["tenant"]["id"])


def test_repeated_key_records_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    with Session(clean_db) as db, db.begin():
        a = service.record(db, _tenant(s), "ai.answer", "local-rules", "LOCAL", "answer", 1, "k-1")
        b = service.record(db, _tenant(s), "ai.answer", "local-rules", "LOCAL", "answer", 1, "k-1")
        assert a.id == b.id
        assert a.rate_card_version == rates.RATE_CARD_VERSION
        assert (a.estimated_cost_minor, a.customer_charge_minor) == rates.price("ai.answer", 1)
        assert a.currency == "INR" and a.period == a.occurred_at.strftime("%Y-%m")
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(UsageEvent)) == 1


def test_concurrent_records_with_one_key_make_one_row(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    barrier = threading.Barrier(4)

    def run() -> None:
        with Session(clean_db) as db, db.begin():
            barrier.wait()
            service.record(
                db, _tenant(s), "browser.action", "local-browser", "LOCAL", "action", 1, "same"
            )

    ts = [threading.Thread(target=run) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(UsageEvent)) == 1


def test_rate_card_prices_minutes(api) -> None:  # type: ignore[no-untyped-def]
    cost, charge = rates.price("meeting.participant_minutes", 30)
    assert cost >= 0 and charge >= cost
    assert rates.price("meeting.participant_minutes", 60)[1] == 2 * charge


def test_events_endpoint_is_tenant_scoped_and_role_checked(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    other = setup(api, email="x@x.test")
    with Session(clean_db) as db, db.begin():
        service.record(
            db,
            _tenant(s),
            "demo.session",
            "livekit",
            "LOCAL",
            "session",
            1,
            "d-1",
            source_ref="sess-1",
            metadata={"session": "sess-1"},
        )
        service.record(db, _tenant(other), "demo.session", "livekit", "LOCAL", "session", 1, "d-1")
    r = s["c"].get("/api/v1/usage/events", headers=s["h"])
    assert r.status_code == 200, r.text
    rows = r.json()["data"]
    assert len(rows) == 1 and rows[0]["feature"] == "demo.session" and rows[0]["mode"] == "LOCAL"
    assert rows[0]["rate_card_version"] == rates.RATE_CARD_VERSION
    r = s["c"].get("/api/v1/usage/events?source_ref=nope", headers=s["h"])
    assert r.json()["data"] == []
    member = api()
    u = register(member, "m@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_member")
    assert member.get("/api/v1/usage/events", headers=s["h"]).status_code == 403


def test_unknown_feature_is_refused(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    import pytest

    s = setup(api)
    with Session(clean_db) as db, pytest.raises(ValueError):
        service.record(db, _tenant(s), "free.lunch", "x", "LOCAL", "unit", 1, "z")
