"""Shared P9 test helpers: a simulated meeting adapter and a guest already in the lobby."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, update
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoSession
from app.modules.meeting import adapter as adapter_mod
from tests.demo_helpers import demo_setup, published_demo, schedule


@pytest.fixture
def sim(monkeypatch: pytest.MonkeyPatch) -> adapter_mod.SimulatedAdapter:
    s = adapter_mod.SimulatedAdapter()
    monkeypatch.setattr(adapter_mod, "get_adapter", lambda: s)
    return s


@pytest.fixture
def no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def soon(minutes: int = 6) -> str:
    return (datetime.now(UTC) + timedelta(minutes=minutes)).isoformat()


def set_session(engine: Engine, session_id: str, **values: Any) -> None:
    with Session(engine) as db, db.begin():
        db.execute(
            update(DemoSession).where(DemoSession.id == uuid.UUID(session_id)).values(**values)
        )


def in_lobby(api, **demo_kw: Any) -> tuple[dict[str, Any], dict[str, Any], str, Any]:  # type: ignore[no-untyped-def]
    """Owner setup, a shared session starting in 6 minutes, and a guest who joined the lobby.
    Returns (setup, session, participant_token, guest_client)."""
    s = demo_setup(api)
    out = schedule(s, published_demo(s, **demo_kw), soon()).json()["data"]
    token = out["join_url"].rsplit("/", 1)[1]
    guest = api()
    r = guest.post(
        f"/api/v1/public/demo-invites/{token}/join", json={"display_name": "Ana", "consent": True}
    )
    assert r.status_code == 201, r.text
    return s, out["session"], r.json()["data"]["participant_token"], guest


def room_token(guest: Any, pt: str) -> Any:
    return guest.post("/api/v1/public/demo-room/token", headers={"X-Participant-Token": pt})
