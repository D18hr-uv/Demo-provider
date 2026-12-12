"""P7-01 conversation/message/suppression/webhook schema invariants."""

import uuid

import pytest
from sqlalchemy import Engine, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from app.modules.conversations.models import (
    Conversation,
    Message,
    SuppressionRecord,
    WebhookEvent,
)
from app.modules.crm import service as crm
from tests.orchestration_helpers import setup


def _conv(s: dict, **kw) -> Conversation:  # type: ignore[type-arg]
    base = {
        "tenant_id": uuid.UUID(s["tenant"]["id"]),
        "lead_id": uuid.UUID(s["lead"]["id"]),
        "contact_id": uuid.UUID(s["lead"]["contact"]["id"]),
        "channel": "email",
        "reply_token": uuid.uuid4().hex,
    }
    return Conversation(**{**base, **kw})


def test_conversation_unique_per_lead_channel(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    with Session(clean_db) as db, db.begin():
        db.add(_conv(s))
    with pytest.raises(IntegrityError), Session(clean_db) as db, db.begin():
        db.add(_conv(s))
    with Session(clean_db) as db, db.begin():
        db.add(_conv(s, channel="sms"))  # another channel is a separate conversation


def test_message_tenant_fk_rejects_cross_tenant_conversation(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = setup(api, "a@x.test")
    b = setup(api, "b@x.test")
    with Session(clean_db) as db, db.begin():
        conv = _conv(a)
        db.add(conv)
        db.flush()
        conv_id = conv.id
    with pytest.raises(IntegrityError), Session(clean_db) as db, db.begin():
        db.add(
            Message(
                tenant_id=uuid.UUID(b["tenant"]["id"]),
                conversation_id=conv_id,
                direction="out",
                sender_type="human",
                body="hi",
                status="queued",
                provider_mode="LOCAL",
            )
        )


def test_suppression_is_append_only(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    tid = uuid.UUID(s["tenant"]["id"])
    with Session(clean_db) as db, db.begin():
        db.add(
            SuppressionRecord(
                tenant_id=tid, subject_match_key="k", channel="all", reason="opt_out", source="api"
            )
        )
    with pytest.raises(DBAPIError), Session(clean_db) as db, db.begin():
        db.execute(update(SuppressionRecord).values(reason="manual"))
    with pytest.raises(IntegrityError), Session(clean_db) as db, db.begin():
        db.add(
            SuppressionRecord(
                tenant_id=tid, subject_match_key="k", channel="all", reason="manual", source="api"
            )
        )


def test_webhook_event_unique_per_provider(clean_db: Engine) -> None:
    with Session(clean_db) as db, db.begin():
        db.add(
            WebhookEvent(provider="local-email", event_id="e1", verified=True, status="processed")
        )
        db.add(WebhookEvent(provider="other", event_id="e1", verified=True, status="processed"))
    with pytest.raises(IntegrityError), Session(clean_db) as db, db.begin():
        db.add(
            WebhookEvent(provider="local-email", event_id="e1", verified=True, status="duplicate")
        )


def test_activity_accepts_contact_actor(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    with Session(clean_db) as db, db.begin():
        crm.record_activity(
            db,
            uuid.UUID(s["tenant"]["id"]),
            "lead",
            uuid.UUID(s["lead"]["id"]),
            "message.received",
            None,
            "Reply received",
            actor_type="contact",
        )
        n = db.execute(text("SELECT count(*) FROM activities WHERE actor_type='contact'")).scalar()
    assert n == 1
