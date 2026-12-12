"""P7-05 inbound replies (J-03): authenticated, deduplicated, never merged across tenants."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.conversations import inbound
from app.modules.conversations.models import Conversation, Message, WebhookEvent
from app.modules.crm.models import Activity
from app.modules.orchestration import worker
from tests.conversation_helpers import queue_message, row
from tests.orchestration_helpers import setup

FAKE_SENT = "<sent-1@aisw.local>"


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _sent(engine: Engine, s: dict[str, Any], ref: str = FAKE_SENT) -> dict[str, Any]:
    """An email conversation with one delivered outbound message (provider_ref = ref)."""
    q = queue_message(engine, s)
    with Session(engine) as db, db.begin():
        m = db.get(Message, q["message"])
        assert m is not None
        m.status, m.provider_ref = "delivered", ref
        conv = db.get(Conversation, q["conversation"])
        assert conv is not None
        token = conv.reply_token
    return {**q, "token": token}


def _event(s: dict[str, Any], token: str | None, text: str, **kw: Any) -> inbound.InboundEmail:
    base: dict[str, Any] = {
        "event_id": uuid.uuid4().hex,
        "from_address": s["lead"]["contact"]["email"],
        "to_address": f"reply+{token}@{get_settings().reply_domain}" if token else "x@y.example",
        "subject": "Re: Hello",
        "text": text,
        "in_reply_to": FAKE_SENT,
    }
    return inbound.InboundEmail(**{**base, **kw})


def _ingest(engine: Engine, event: inbound.InboundEmail) -> inbound.IngestResult:
    with Session(engine) as db, db.begin():
        return inbound.ingest_email(db, event, datetime.now(UTC))


def _inbound_messages(engine: Engine) -> list[Message]:
    with Session(engine) as db:
        rows = list(db.scalars(select(Message).where(Message.direction == "in")))
        for r in rows:
            db.expunge(r)
        return rows


def test_reply_updates_conversation_and_timeline(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent(clean_db, s)
    r = _ingest(clean_db, _event(s, q["token"], "Sounds good, tell me more"))
    assert (r.status, r.intent, r.conversation_id) == ("processed", "positive", q["conversation"])
    msgs = _inbound_messages(clean_db)
    assert len(msgs) == 1 and msgs[0].sender_type == "contact" and msgs[0].status == "received"
    assert row(clean_db, Conversation, q["conversation"]).status == "replied"
    with Session(clean_db) as db:
        act = db.scalars(select(Activity).where(Activity.activity_type == "message.received")).one()
    assert act.actor_type == "contact" and "Sounds good" in act.summary


def test_duplicate_event_processed_once(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent(clean_db, s)
    e = _event(s, q["token"], "Sounds good")
    assert _ingest(clean_db, e).status == "processed"
    assert _ingest(clean_db, e).status == "duplicate"
    assert len(_inbound_messages(clean_db)) == 1


def test_unknown_token_is_unmatched_and_writes_nothing(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    _sent(clean_db, s)
    r = _ingest(clean_db, _event(s, "nope", "hi", in_reply_to=None))
    assert r.status == "unmatched"
    assert _inbound_messages(clean_db) == []
    with Session(clean_db) as db:
        ev = db.scalars(select(WebhookEvent)).one()
    assert ev.status == "unmatched" and ev.tenant_id is None


def test_cross_tenant_mismatch_is_unmatched(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = setup(api, "a@x.test")
    b = setup(api, "b@x.test")
    _sent(clean_db, a, ref="<a-msg@aisw.local>")
    qb = _sent(clean_db, b, ref="<b-msg@aisw.local>")
    # Token names tenant B's thread, In-Reply-To names tenant A's message: ambiguous.
    r = _ingest(clean_db, _event(b, qb["token"], "hello", in_reply_to="<a-msg@aisw.local>"))
    assert r.status == "unmatched"
    assert _inbound_messages(clean_db) == []


def test_sender_mismatch_is_unmatched(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent(clean_db, s)
    r = _ingest(clean_db, _event(s, q["token"], "STOP", from_address="someone@else.example"))
    assert r.status == "unmatched"
    assert _inbound_messages(clean_db) == []


def test_stop_reply_suppresses_and_cancels_queued(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent(clean_db, s)
    pending = queue_message(clean_db, s)  # a human message still waiting to go
    r = _ingest(clean_db, _event(s, q["token"], "STOP"))
    assert r.intent == "opt_out"
    assert row(clean_db, Message, pending["message"]).status == "cancelled"
    assert row(clean_db, Conversation, q["conversation"]).status == "closed"
    c = s["c"].get(f"/api/v1/conversations/{q['conversation']}", headers=s["h"]).json()["data"]
    assert c["suppressed"] is True


def test_reply_cancels_queued_agent_followup_but_keeps_human_message(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent(clean_db, s)
    agent_msg = queue_message(clean_db, s, sender_type="agent")
    human_msg = queue_message(clean_db, s, sender_type="human")
    _ingest(clean_db, _event(s, q["token"], "Sounds good"))
    m = row(clean_db, Message, agent_msg["message"])
    assert (m.status, m.error_code) == ("cancelled", "REPLIED")
    assert row(clean_db, Message, human_msg["message"]).status == "queued"


def test_question_reply_needs_a_person(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent(clean_db, s)
    _ingest(clean_db, _event(s, q["token"], "What does it cost?"))
    assert row(clean_db, Conversation, q["conversation"]).status == "needs_human"


def test_webhook_route_rejects_unsigned(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    q = _sent(clean_db, s)
    e = _event(s, q["token"], "hi")
    body = json.dumps(e.__dict__).encode()
    c = api()
    r = c.post("/api/v1/webhooks/local-email", content=body)
    assert r.status_code == 401
    ts = str(int(datetime.now(UTC).timestamp()))
    headers = {
        "X-AISW-Timestamp": ts,
        "X-AISW-Signature": inbound.sign(get_settings().webhook_secret, ts, body),
        "Content-Type": "application/json",
    }
    r = c.post("/api/v1/webhooks/local-email", content=body, headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "processed"
    assert c.post("/api/v1/webhooks/unknown", content=body, headers=headers).status_code == 404
    with Session(clean_db) as db:
        assert len(db.scalars(select(WebhookEvent)).all()) == 1  # the unsigned call left no trace


def test_simulate_reply_route(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    c, h = s["c"], s["h"]
    conv = c.post(
        "/api/v1/conversations", headers=h, json={"lead_id": s["lead"]["id"], "channel": "email"}
    ).json()["data"]
    url = f"/api/v1/conversations/{conv['id']}/simulate-reply"
    early = c.post(url, headers=h, json={"text": "hi"})
    assert early.status_code == 409  # nothing has been sent yet
    c.post(
        f"/api/v1/conversations/{conv['id']}/messages",
        headers=h,
        json={"subject": "Hello", "body": "Hi Aarav"},
    )
    worker.run_pending(clean_db)
    r = c.post(url, headers=h, json={"text": "Sounds good, tell me more"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["intent"] == "positive"
    msgs = c.get(f"/api/v1/conversations/{conv['id']}/messages", headers=h).json()["data"]
    assert [m["direction"] for m in msgs] == ["out", "in"]
