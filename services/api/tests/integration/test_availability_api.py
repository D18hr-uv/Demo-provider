"""P8-03 availability settings and the race-safe conflict check (no silent double booking)."""

import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.demos.models import DemoConfig, DemoSession
from app.modules.scheduling import availability
from tests.orchestration_helpers import setup

START = datetime(2027, 1, 11, 9, tzinfo=UTC)


def test_default_then_update(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    got = s["c"].get("/api/v1/scheduling/availability", headers=s["h"]).json()["data"]
    assert got["saved"] is False and got["weekly"]["mon"] == [["09:00", "17:00"]]
    body = {
        "timezone": "Europe/London",
        "weekly": {"mon": [["10:00", "12:00"]]},
        "holidays": ["2027-12-25"],
        "buffer_minutes": 15,
        "min_notice_minutes": 60,
        "booking_window_days": 14,
        "max_concurrent": 1,
    }
    r = s["c"].put("/api/v1/scheduling/availability", headers=s["h"], json=body)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["saved"] is True and r.json()["data"]["buffer_minutes"] == 15


@pytest.mark.parametrize(
    "bad",
    [
        {"timezone": "Mars/Base"},
        {"weekly": {"mon": [["12:00", "10:00"]]}},
        {"weekly": {"funday": [["09:00", "10:00"]]}},
        {"weekly": {"mon": [["9am", "10:00"]]}},
        {"buffer_minutes": 500},
    ],
)
def test_invalid_availability_is_422(api, bad: dict[str, Any]) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    body = {"timezone": "UTC", "weekly": {}, **bad}
    r = s["c"].put("/api/v1/scheduling/availability", headers=s["h"], json=body)
    assert r.status_code == 422


def test_analyst_cannot_change_availability(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from tests.conftest import add_member, register

    s = setup(api)
    c2 = api()
    u = register(c2, "a@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "analyst")
    r = c2.put("/api/v1/scheduling/availability", headers=s["h"], json={"timezone": "UTC"})
    assert r.status_code == 403


def _config(engine: Engine, s: dict[str, Any]) -> tuple[uuid.UUID, uuid.UUID]:
    with Session(engine) as db, db.begin():
        c = DemoConfig(
            tenant_id=uuid.UUID(s["tenant"]["id"]),
            business_id=uuid.UUID(s["business"]["id"]),
            name="Tour",
            demo_type="software",
            duration_minutes=30,
        )
        db.add(c)
        db.flush()
        return c.tenant_id, c.id


def test_concurrent_reserve_never_double_books(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    tenant_id, config_id = _config(clean_db, s)
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def book() -> None:
        with Session(clean_db) as db, db.begin():
            barrier.wait()
            try:
                availability.reserve(db, tenant_id, START, START + timedelta(minutes=30))
            except AppError as e:
                outcomes.append(e.code)
                return
            db.add(
                DemoSession(
                    tenant_id=tenant_id,
                    demo_config_id=config_id,
                    demo_version=1,
                    mode="booking",
                    start_at=START,
                    end_at=START + timedelta(minutes=30),
                    timezone="UTC",
                    capacity=1,
                )
            )
            outcomes.append("ok")

    threads = [threading.Thread(target=book) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["SLOT_TAKEN", "ok"]
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(DemoSession)) == 1


def test_cancelled_session_frees_the_slot(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    tenant_id, config_id = _config(clean_db, s)
    with Session(clean_db) as db, db.begin():
        db.add(
            DemoSession(
                tenant_id=tenant_id,
                demo_config_id=config_id,
                demo_version=1,
                mode="booking",
                start_at=START,
                end_at=START + timedelta(minutes=30),
                timezone="UTC",
                capacity=1,
                status="cancelled",
            )
        )
    with Session(clean_db) as db, db.begin():
        availability.reserve(db, tenant_id, START, START + timedelta(minutes=30))
