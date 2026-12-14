"""P11 (found by the investor E2E): a session the AI host takes live records when it started,
so it is metered, its report shows a duration and analytics count its length."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.demos import lifecycle
from app.modules.demos.models import DemoSession
from app.modules.usage.models import UsageEvent
from tests.demo_helpers import approved_source, demo_setup, published_demo, schedule
from tests.meeting_helpers import set_session, soon


def test_claiming_live_sets_started_at_and_ending_meters(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    approved_source(s)
    sid = schedule(s, published_demo(s), soon(10)).json()["data"]["session"]["id"]
    set_session(clean_db, sid, status="waiting")
    went_live = datetime.now(UTC)
    with Session(clean_db) as db, db.begin():
        won = lifecycle.claim(db, uuid.UUID(sid), "waiting", "live", now=went_live)
        assert won is not None and won.started_at == went_live
    with Session(clean_db) as db, db.begin():
        lifecycle.claim(
            db, uuid.UUID(sid), "live", "completed", now=went_live + timedelta(minutes=5)
        )
    with Session(clean_db) as db:
        row = db.get(DemoSession, uuid.UUID(sid))
        assert row is not None and row.started_at == went_live
        features = db.scalars(select(UsageEvent.feature).where(UsageEvent.source_ref == sid)).all()
    assert "demo.session" in features
