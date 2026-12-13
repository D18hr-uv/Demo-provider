"""P8-06 public join + lobby (DEMO-006/007): scoped tokens, one generic refusal, atomic uses,
capacity, lobby window, consent, rejoin without consuming a use."""

import threading
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoEvent, DemoInvite, DemoParticipant
from tests.demo_helpers import demo_setup, published_demo, schedule


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _soon(minutes: int = 6) -> str:
    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def _shared(api, start: str | None = None, **kw: Any) -> tuple[dict[str, Any], dict[str, Any], str]:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    out = schedule(s, published_demo(s), start or _soon(), **kw).json()["data"]
    return s, out["session"], out["join_url"].rsplit("/", 1)[1]


def _join(c: Any, token: str, name: str = "Guest", **kw: Any) -> Any:
    body = {"display_name": name, "consent": True, **kw}
    return c.post(f"/api/v1/public/demo-invites/{token}/join", json=body)


def test_details_disclose_ai_and_recording(api) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api)
    r = api().get(f"/api/v1/public/demo-invites/{token}")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert "AI assistant" in d["disclosure"] and d["recording"] is False
    assert d["transcription"] is False and d["privacy_notice"]
    assert d["room_mode"] == "PLANNED" and d["role"] == "attendee"
    assert "@" not in str(d)
    assert d["start_at"].endswith("+00:00")


def test_join_enters_lobby_and_records_event(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api)
    r = _join(api(), token, email="guest@visitor.example.com")
    assert r.status_code == 201, r.text
    out = r.json()["data"]
    lobby = (
        api()
        .get("/api/v1/public/demo-lobby", headers={"X-Participant-Token": out["participant_token"]})
        .json()["data"]
    )
    assert lobby["you"]["display_name"] == "Guest" and lobby["status"] == "scheduled"
    with Session(clean_db) as db:
        p = db.scalars(select(DemoParticipant)).one()
        assert p.token_hash != out["participant_token"]
        ev = db.scalars(select(DemoEvent).where(DemoEvent.event_type == "participant.joined")).one()
    assert "guest@" not in str(ev.data_redacted) and "Guest" not in str(ev.data_redacted)
    detail = s["c"].get(f"/api/v1/demo-sessions/{sess['id']}", headers=s["h"]).json()["data"]
    assert detail["participants"][0]["display_name"] == "Guest"


def _expire(engine: Engine) -> None:
    with Session(engine) as db, db.begin():
        db.execute(update(DemoInvite).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))


def _revoke(engine: Engine) -> None:
    with Session(engine) as db, db.begin():
        db.execute(update(DemoInvite).values(revoked_at=datetime.now(UTC)))


def _use_up(engine: Engine) -> None:
    with Session(engine) as db, db.begin():
        db.execute(update(DemoInvite).values(use_count=DemoInvite.max_uses))


@pytest.mark.parametrize("spoil", ["expired", "revoked", "used_up", "cancelled", "unknown"])
def test_unusable_tokens_get_one_answer(api, clean_db: Engine, spoil: str) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api)
    if spoil == "expired":
        _expire(clean_db)
    elif spoil == "revoked":
        _revoke(clean_db)
    elif spoil == "used_up":
        _use_up(clean_db)
    elif spoil == "cancelled":
        s["c"].post(f"/api/v1/demo-sessions/{sess['id']}/cancel", headers=s["h"], json={})
    else:
        token = "x" * 32
    visitor = api()
    for r in (visitor.get(f"/api/v1/public/demo-invites/{token}"), _join(visitor, token)):
        assert r.status_code == 404
        assert r.json()["error"]["code"] == "INVITE_UNAVAILABLE"
    with Session(clean_db) as db:
        assert db.scalars(select(DemoParticipant)).all() == []


def test_lobby_not_open_yet(api) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api, start=(datetime.now(UTC) + timedelta(days=2)).isoformat())
    r = _join(api(), token)
    assert r.status_code == 409 and r.json()["error"]["code"] == "LOBBY_NOT_OPEN"
    assert r.json()["error"]["details"][0]["opens_at"]


def test_consent_is_required(api) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api)
    assert _join(api(), token, consent=False).status_code == 422


def test_capacity_and_max_uses_hold_under_race(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api, capacity=2, max_uses=10)
    codes: list[int] = []
    barrier = threading.Barrier(4)

    def go(i: int) -> None:
        c = api()
        barrier.wait()
        codes.append(_join(c, token, name=f"G{i}").status_code)

    threads = [threading.Thread(target=go, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [201, 201, 409, 409]
    with Session(clean_db) as db:
        assert len(db.scalars(select(DemoParticipant)).all()) == 2


def test_rejoin_does_not_consume_a_use(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api, max_uses=1)
    c = api()
    pt = _join(c, token).json()["data"]["participant_token"]
    left = c.post(f"/api/v1/public/demo-invites/{token}/leave", headers={"X-Participant-Token": pt})
    assert left.status_code == 200
    r = c.post(
        f"/api/v1/public/demo-invites/{token}/join",
        headers={"X-Participant-Token": pt},
        json={"display_name": "Guest", "consent": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["participant_token"] == pt
    with Session(clean_db) as db:
        assert db.scalars(select(DemoInvite.use_count)).one() == 1
        assert db.scalars(select(DemoParticipant.left_at)).one() is None
    assert _join(api(), token, name="Other").status_code == 404  # the one use is gone


def test_participant_token_is_scoped_to_its_session(api) -> None:  # type: ignore[no-untyped-def]
    s, sess, token = _shared(api)
    pt = _join(api(), token).json()["data"]["participant_token"]
    s2 = demo_setup(api, email="two@x.test")
    out = schedule(s2, published_demo(s2), _soon(7)).json()["data"]
    other_token = out["join_url"].rsplit("/", 1)[1]
    r = api().post(
        f"/api/v1/public/demo-invites/{other_token}/leave", headers={"X-Participant-Token": pt}
    )
    assert r.status_code == 404
    assert (
        api().get("/api/v1/public/demo-lobby", headers={"X-Participant-Token": "nope"}).status_code
        == 404
    )


def test_email_required_when_registration_asks(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = published_demo(s, access={"registration": "name_email"})
    token = schedule(s, d, _soon()).json()["data"]["join_url"].rsplit("/", 1)[1]
    r = _join(api(), token)
    assert r.status_code == 422 and r.json()["error"]["code"] == "EMAIL_REQUIRED"
    assert _join(api(), token, email="g@visitor.example.com").status_code == 201
