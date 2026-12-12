"""P7-06 website chat: AI disclosure, cited answers, handoff, abuse limits, retention."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.modules.conversations import chat
from app.modules.conversations.models import Conversation, Message
from tests.conftest import upload
from tests.orchestration_helpers import setup

FAQ = (
    b"Northstar Flow pricing\n\n"
    b"Northstar Flow costs 49 dollars per user per month with annual billing.\n\n"
    b"Every plan includes approval workflows and automatic follow-up reminders."
)


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _widget(s: dict[str, Any], enabled: bool = True) -> dict[str, Any]:
    r = s["c"].put(
        f"/api/v1/businesses/{s['business']['id']}/chat-widget",
        headers=s["h"],
        json={"enabled": enabled},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _knowledge(s: dict[str, Any]) -> None:
    src = upload(s["c"], s["h"], FAQ, business_id=s["business"]["id"]).json()["data"]
    r = s["c"].post(f"/api/v1/knowledge/sources/{src['id']}/approve", headers=s["h"])
    assert r.status_code == 200, r.text


def _session(c: Any, key: str) -> dict[str, Any]:
    r = c.post(f"/api/v1/public/chat/{key}/sessions")
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _say(c: Any, key: str, token: str, text: str) -> Any:
    return c.post(
        f"/api/v1/public/chat/{key}/messages",
        headers={"X-Chat-Session": token},
        json={"text": text},
    )


def test_disabled_widget_404(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s, enabled=False)
    visitor = api()
    assert visitor.get(f"/api/v1/public/chat/{w['widget_key']}").status_code == 404
    assert visitor.post(f"/api/v1/public/chat/{w['widget_key']}/sessions").status_code == 404
    assert visitor.get("/api/v1/public/chat/unknown").status_code == 404


def test_config_shows_disclosure_and_privacy_notice(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s)
    assert w["public_path"] == f"/chat/{w['widget_key']}"
    cfg = api().get(f"/api/v1/public/chat/{w['widget_key']}").json()["data"]
    assert cfg["business_name"] == "Northstar Flow"
    assert cfg["disclosure"] == chat.AI_DISCLOSURE
    assert "30 days" in cfg["privacy_notice"] and cfg["retention_days"] == 30


def test_question_answered_from_approved_knowledge(
    api, clean_db: Engine
) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    _knowledge(s)
    w = _widget(s)
    visitor = api()
    sess = _session(visitor, w["widget_key"])
    r = _say(visitor, w["widget_key"], sess["session_token"], "How much does it cost per user?")
    assert r.status_code == 201, r.text
    msgs = r.json()["data"]
    assert [m["sender_type"] for m in msgs] == ["visitor", "agent"]
    assert "49 dollars" in msgs[1]["body"] and "Source:" in msgs[1]["body"]


def test_unknown_question_abstains_and_offers_handoff(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s)
    visitor = api()
    sess = _session(visitor, w["widget_key"])
    msgs = _say(visitor, w["widget_key"], sess["session_token"], "Do you sell bicycles?").json()
    assert msgs["data"][1]["body"] == chat.ABSTAIN


def test_handoff_stops_ai_and_flags_needs_human(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s)
    visitor = api()
    sess = _session(visitor, w["widget_key"])
    hdr = {"X-Chat-Session": sess["session_token"]}
    r = visitor.post(
        f"/api/v1/public/chat/{w['widget_key']}/handoff",
        headers=hdr,
        json={"name": "Meera", "email": "meera@brightmail.example.com"},
    )
    assert r.status_code == 200, r.text
    msgs = _say(visitor, w["widget_key"], sess["session_token"], "Are you there?").json()["data"]
    assert [m["sender_type"] for m in msgs] == ["visitor"]  # no AI answer after handoff
    inbox = s["c"].get("/api/v1/conversations?status=needs_human", headers=s["h"]).json()["data"]
    assert len(inbox) == 1 and inbox[0]["channel"] == "webchat"
    assert inbox[0]["visitor_label"] == "Meera" and inbox[0]["handling"] == "human"


def test_staff_reply_delivered_to_visitor(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s)
    visitor = api()
    sess = _session(visitor, w["widget_key"])
    r = s["c"].post(
        f"/api/v1/conversations/{sess['conversation_id']}/messages",
        headers=s["h"],
        json={"body": "Hi, Priya here. How can I help?"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["data"]["status"] == "delivered"
    seen = visitor.get(
        f"/api/v1/public/chat/{w['widget_key']}/messages",
        headers={"X-Chat-Session": sess["session_token"]},
    ).json()["data"]["messages"]
    assert seen[-1]["body"] == "Hi, Priya here. How can I help?"
    assert seen[-1]["sender_type"] == "human"


def test_session_token_required_and_bound_to_widget(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = setup(api, "a@x.test")
    b = setup(api, "b@x.test")
    wa, wb = _widget(a), _widget(b)
    visitor = api()
    sess = _session(visitor, wa["widget_key"])
    assert _say(visitor, wa["widget_key"], "wrong", "hi").status_code == 401
    assert visitor.get(f"/api/v1/public/chat/{wa['widget_key']}/messages").status_code == 401
    # A valid token for widget A is useless against widget B.
    assert _say(visitor, wb["widget_key"], sess["session_token"], "hi").status_code == 401


def test_text_too_long_422(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s)
    visitor = api()
    sess = _session(visitor, w["widget_key"])
    r = _say(visitor, w["widget_key"], sess["session_token"], "x" * (chat.MAX_TEXT + 1))
    assert r.status_code == 422


def test_rate_limit_429(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s)
    visitor = api()
    sess = _session(visitor, w["widget_key"])
    codes = [
        _say(visitor, w["widget_key"], sess["session_token"], f"q{i}").status_code
        for i in range(chat.PER_MINUTE + 1)
    ]
    assert codes[:-1] == [201] * chat.PER_MINUTE
    assert codes[-1] == 429


def test_purge_removes_expired_chats_only(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    w = _widget(s)
    visitor = api()
    old = _session(visitor, w["widget_key"])
    fresh = _session(visitor, w["widget_key"])
    long_ago = datetime.now(UTC) - timedelta(days=31)
    with Session(clean_db) as db, db.begin():
        db.execute(
            update(Conversation)
            .where(Conversation.id == old["conversation_id"])
            .values(last_message_at=long_ago, created_at=long_ago)
        )
    assert chat.purge_chat(clean_db, datetime.now(UTC)) == 1
    with Session(clean_db) as db:
        left = db.scalars(select(Conversation.id)).all()
        orphan = db.scalars(
            select(Message).where(Message.conversation_id == old["conversation_id"])
        ).all()
    assert [str(x) for x in left] == [fresh["conversation_id"]] and orphan == []
