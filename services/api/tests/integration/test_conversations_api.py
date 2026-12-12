"""P7-03/04 conversations API: composer preview, policy-evaluated send requests."""

import uuid

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.conversations import suppression
from app.modules.conversations.models import CommunicationAttempt
from app.modules.crm.models import Contact
from app.modules.orchestration.models import Task
from tests.conftest import add_member, register
from tests.orchestration_helpers import setup


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _open(s: dict, channel: str = "email") -> dict:  # type: ignore[type-arg]
    r = s["c"].post(
        "/api/v1/conversations",
        headers=s["h"],
        json={"lead_id": s["lead"]["id"], "channel": channel},
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["data"]


def _send(s: dict, conv_id: str, body: str = "Hello there", subject: str = "Hi"):  # type: ignore[no-untyped-def,type-arg]
    return s["c"].post(
        f"/api/v1/conversations/{conv_id}/messages",
        headers=s["h"],
        json={"subject": subject, "body": body},
    )


def test_open_is_get_or_create(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    a, b = _open(s), _open(s)
    assert a["id"] == b["id"]
    assert a["provider_mode"] == "LOCAL" and a["recipient"] == s["lead"]["contact"]["email"]
    assert a["suppressed"] is False


def test_send_email_queues_message_and_task(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    conv = _open(s)
    r = _send(s, conv["id"])
    assert r.status_code == 201, r.text
    m = r.json()["data"]
    assert (m["status"], m["provider_mode"], m["direction"]) == ("queued", "LOCAL", "out")
    assert m["policy"]["outcome"] == "ALLOW"
    assert "Reply STOP to opt out" in m["body"]
    with Session(clean_db) as db:
        att = db.scalars(select(CommunicationAttempt)).one()
        task = db.scalars(select(Task).where(Task.kind == "message.send")).one()
    assert task.ref_id == att.id and att.recipient == s["lead"]["contact"]["email"]
    msgs = s["c"].get(f"/api/v1/conversations/{conv['id']}/messages", headers=s["h"]).json()
    assert [x["id"] for x in msgs["data"]] == [m["id"]]


def test_send_to_suppressed_contact_is_blocked(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    conv = _open(s)
    with Session(clean_db) as db, db.begin():
        contact = db.get(Contact, uuid.UUID(s["lead"]["contact"]["id"]))
        assert contact is not None
        suppression.suppress_contact(db, uuid.UUID(s["tenant"]["id"]), contact, "opt_out", "api")
    r = _send(s, conv["id"])
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "SEND_BLOCKED"
    assert err["details"][0]["code"] == "SUPPRESSED"
    assert _open(s)["suppressed"] is True
    with Session(clean_db) as db:
        assert db.scalars(select(CommunicationAttempt)).all() == []


def test_lead_without_phone_cannot_send_sms(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    conv = _open(s, "sms")
    r = _send(s, conv["id"])
    assert r.status_code == 422 and r.json()["error"]["details"][0]["code"] == "MISSING_ADDRESS"


def test_simulated_channel_message_labelled_simulated(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    conv = _open(s, "linkedin")
    assert conv["provider_mode"] == "SIMULATED"
    m = _send(s, conv["id"]).json()["data"]
    assert m["provider_mode"] == "SIMULATED" and m["status"] == "queued"


def test_analyst_cannot_send(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    conv = _open(s)
    c2 = api()
    u = register(c2, "viewer@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "analyst")
    r = c2.post(
        f"/api/v1/conversations/{conv['id']}/messages",
        headers=s["h"],
        json={"subject": "x", "body": "y"},
    )
    assert r.status_code == 403
    assert c2.get(f"/api/v1/conversations/{conv['id']}", headers=s["h"]).status_code == 200


def test_preview_shows_mode_footer_and_policy(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    conv = _open(s)
    r = s["c"].post(
        f"/api/v1/conversations/{conv['id']}/preview",
        headers=s["h"],
        json={"subject": "Hi", "body": "Hello"},
    )
    p = r.json()["data"]
    assert p["provider_mode"] == "LOCAL" and p["to"] == s["lead"]["contact"]["email"]
    assert p["text"].startswith("Hello\n\n--\n") and p["policy"]["outcome"] == "ALLOW"
    d = s["c"].get(f"/api/v1/conversations/{conv['id']}/draft", headers=s["h"]).json()["data"]
    assert d["body"].startswith("Hi Aarav,")


def test_conversation_is_tenant_scoped(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = setup(api, "a@x.test")
    b = setup(api, "b@x.test")
    conv = _open(a)
    assert b["c"].get(f"/api/v1/conversations/{conv['id']}", headers=b["h"]).status_code == 404
    assert _send(b, conv["id"]).status_code == 404


def test_handling_can_be_taken_over(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    conv = _open(s)
    r = s["c"].patch(
        f"/api/v1/conversations/{conv['id']}", headers=s["h"], json={"handling": "human"}
    )
    assert r.status_code == 200 and r.json()["data"]["handling"] == "human"
    listed = s["c"].get("/api/v1/conversations", headers=s["h"]).json()["data"]
    assert [c["id"] for c in listed] == [conv["id"]]
