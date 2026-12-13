"""P9-02/03: room tokens for admitted guests and staff, least privilege, capabilities."""

from typing import Any

import jwt
import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoEvent
from tests.conftest import create_tenant, register
from tests.demo_helpers import upload_asset
from tests.meeting_helpers import in_lobby, room_token, set_session

pytestmark = pytest.mark.usefixtures("no_worker")


def _video(token: str) -> dict[str, Any]:
    return jwt.decode(token, "secret", algorithms=["HS256"])["video"]  # type: ignore[no-any-return]


def test_guest_gets_attendee_token_when_room_is_open(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    assert room_token(guest, pt).json()["error"]["code"] == "ROOM_NOT_OPEN"
    set_session(clean_db, sess["id"], status="waiting")
    r = room_token(guest, pt)
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["role"] == "attendee" and d["room"] == f"demo-{sess['id']}"
    assert d["provider_mode"] == "SIMULATED" and "AI assistant" in d["disclosure"]
    assert d["controller"] == "ai" and d["host_state"] == "none"
    v = _video(d["token"])
    assert v["canPublish"] is True and v["room"] == d["room"]
    assert sim.rooms == [d["room"]]
    with Session(clean_db) as db:
        ev = db.scalars(select(DemoEvent).where(DemoEvent.event_type == "room.token_issued")).one()
        assert d["token"] not in str(ev.data_redacted)


@pytest.mark.parametrize("spoil", ["left", "cancelled", "unknown"])
def test_no_token_for_unusable_participants(api, clean_db: Engine, sim, spoil: str) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="waiting")
    if spoil == "left":
        from datetime import UTC, datetime

        from sqlalchemy import update

        from app.modules.demos.models import DemoParticipant

        with Session(clean_db) as db, db.begin():
            db.execute(update(DemoParticipant).values(left_at=datetime.now(UTC)))
    if spoil == "cancelled":
        set_session(clean_db, sess["id"], status="cancelled")
    r = room_token(guest, "nope-" + pt if spoil == "unknown" else pt)
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "PARTICIPANT_UNAVAILABLE"


def test_staff_observer_is_read_only_and_cohost_can_publish(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="live")
    url = f"/api/v1/demo-sessions/{sess['id']}/room-token"
    obs = s["c"].post(url, headers=s["h"], json={"role": "observer"})
    assert obs.status_code == 200, obs.text
    v = _video(obs.json()["data"]["token"])
    assert v.get("canPublish", False) is False and v.get("canPublishData", False) is False
    co = s["c"].post(url, headers=s["h"], json={"role": "cohost"}).json()["data"]
    assert _video(co["token"])["canPublish"] is True and co["role"] == "cohost"


def test_other_tenant_cannot_get_a_staff_token(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="live")
    other = api()
    register(other, "other@example.test")
    t = create_tenant(other, "Other")
    r = other.post(
        f"/api/v1/demo-sessions/{sess['id']}/room-token",
        headers={"X-Tenant-ID": t["id"]},
        json={"role": "observer"},
    )
    assert r.status_code == 404


def test_room_unavailable_when_meeting_server_is_down(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="waiting")
    sim.up = False
    r = room_token(guest, pt)
    assert r.status_code == 503 and r.json()["error"]["code"] == "ROOM_UNAVAILABLE"


def test_capabilities_manifest(api, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    c = s["c"].get("/api/v1/meeting/capabilities", headers=s["h"]).json()["data"]
    assert c["mode"] == "SIMULATED" and c["voice"] is False and c["recording"] is False


def test_guest_can_fetch_only_this_sessions_published_assets(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    from tests.demo_helpers import create_demo, demo_setup, schedule
    from tests.meeting_helpers import soon

    s = demo_setup(api)
    demo = create_demo(s)
    shown = upload_asset(s, demo["id"]).json()["data"]
    assert s["c"].post(f"/api/v1/demos/{demo['id']}/publish", headers=s["h"]).status_code == 200
    out = schedule(s, demo, soon()).json()["data"]
    later = upload_asset(s, demo["id"], name="b.png").json()["data"]
    token = out["join_url"].rsplit("/", 1)[1]
    guest = api()
    pt = guest.post(
        f"/api/v1/public/demo-invites/{token}/join", json={"display_name": "Ana", "consent": True}
    ).json()["data"]["participant_token"]
    h = {"X-Participant-Token": pt}
    r = guest.get(f"/api/v1/public/demo-room/assets/{shown['id']}", headers=h)
    assert r.status_code == 200 and r.content.startswith(b"\x89PNG")
    assert r.headers["cache-control"] == "private, no-store"
    assert guest.get(f"/api/v1/public/demo-room/assets/{later['id']}", headers=h).status_code == 404
    assert guest.get(f"/api/v1/public/demo-room/assets/{shown['id']}").status_code == 404


def test_guest_and_staff_see_room_state(api, clean_db: Engine, sim) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    set_session(clean_db, sess["id"], status="live", controller="human", current_step=2)
    r = guest.get("/api/v1/public/demo-room/state", headers={"X-Participant-Token": pt})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert (d["status"], d["controller"], d["current_step"]) == ("live", "human", 2)
    assert set(d) == {"status", "controller", "host_state", "current_step", "end_at"}
    staff = s["c"].get(f"/api/v1/demo-sessions/{sess['id']}", headers=s["h"]).json()["data"]
    assert staff["controller"] == "human" and staff["host_state"] == "none"
    assert guest.get("/api/v1/public/demo-room/state").status_code == 404


def test_guest_gets_the_static_presentation_even_when_the_room_is_down(
    api, clean_db: Engine, sim
) -> None:  # type: ignore[no-untyped-def]
    s, sess, pt, guest = in_lobby(api)
    sim.up = False
    r = guest.get("/api/v1/public/demo-room/presentation", headers={"X-Participant-Token": pt})
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["steps"][0]["kind"] == "welcome" and "AI assistant" in d["disclosure"]
    assert set(d) == {"demo_name", "disclosure", "steps"}
