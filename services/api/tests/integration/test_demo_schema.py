"""P8-01/03/05 Demo Studio and scheduling schema invariants."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoConfig, DemoEvent, DemoInvite, DemoSession, DemoVersion
from app.modules.scheduling.models import Booking
from tests.orchestration_helpers import setup

START = datetime(2027, 1, 11, 10, tzinfo=UTC)


def _config(db: Session, s: dict[str, Any]) -> DemoConfig:
    c = DemoConfig(
        tenant_id=uuid.UUID(s["tenant"]["id"]),
        business_id=uuid.UUID(s["business"]["id"]),
        name="Product tour",
        demo_type="software",
        duration_minutes=30,
    )
    db.add(c)
    db.flush()
    return c


def _session(db: Session, c: DemoConfig, tenant_id: uuid.UUID | None = None) -> DemoSession:
    s = DemoSession(
        tenant_id=tenant_id or c.tenant_id,
        demo_config_id=c.id,
        demo_version=1,
        mode="shared",
        start_at=START,
        end_at=START + timedelta(minutes=30),
        timezone="Europe/London",
        capacity=5,
    )
    db.add(s)
    db.flush()
    return s


def test_demo_version_is_append_only(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    with Session(clean_db) as db, db.begin():
        c = _config(db, s)
        db.add(DemoVersion(tenant_id=c.tenant_id, demo_config_id=c.id, version=1, snapshot_json={}))
    with pytest.raises(DBAPIError, match="append-only"), Session(clean_db) as db, db.begin():
        db.execute(text("UPDATE demo_versions SET snapshot_json = '{\"x\": 1}'"))
    with pytest.raises(DBAPIError, match="append-only"), Session(clean_db) as db, db.begin():
        db.execute(text("DELETE FROM demo_versions"))


def test_demo_event_is_append_only(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    with Session(clean_db) as db, db.begin():
        sess = _session(db, _config(db, s))
        db.add(DemoEvent(tenant_id=sess.tenant_id, session_id=sess.id, event_type="x"))
    with pytest.raises(DBAPIError, match="append-only"), Session(clean_db) as db, db.begin():
        db.execute(text("UPDATE demo_events SET event_type = 'y'"))


def test_booking_idempotency_key_unique_per_tenant(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    with Session(clean_db) as db, db.begin():
        c = _config(db, s)
        ids = [_session(db, c).id for _ in range(2)]
        tenant_id = c.tenant_id
    with pytest.raises(IntegrityError), Session(clean_db) as db, db.begin():
        for sid in ids:
            db.add(
                Booking(
                    tenant_id=tenant_id,
                    session_id=sid,
                    attendee_name="A",
                    attendee_email="a@x.example",
                    attendee_timezone="UTC",
                    idempotency_key="k1",
                )
            )


def test_session_rejects_cross_tenant_config(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    other = setup(api, email="other@x.test")
    with pytest.raises(IntegrityError), Session(clean_db) as db, db.begin():
        _session(db, _config(db, s), uuid.UUID(other["tenant"]["id"]))


def test_invite_token_hash_unique(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    with Session(clean_db) as db, db.begin():
        sess = _session(db, _config(db, s))
        tenant_id, session_id = sess.tenant_id, sess.id
    exp = START + timedelta(days=1)
    with pytest.raises(IntegrityError), Session(clean_db) as db, db.begin():
        for _ in range(2):
            db.add(
                DemoInvite(
                    tenant_id=tenant_id,
                    session_id=session_id,
                    token_hash="h",
                    expires_at=exp,
                    max_uses=1,
                )
            )
            db.flush()
