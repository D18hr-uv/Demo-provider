"""P9-01 meeting adapter: capability manifest and least-privilege room tokens."""

import time

import jwt
import pytest

from app.modules.meeting.adapter import LiveKitAdapter, SimulatedAdapter


def _claims(token: str) -> dict:  # type: ignore[type-arg]
    return jwt.decode(token, "secret", algorithms=["HS256"], options={"verify_aud": False})


@pytest.fixture
def lk() -> LiveKitAdapter:
    return LiveKitAdapter("ws://127.0.0.1:7880", "http://127.0.0.1:7880", "devkey", "secret")


def test_livekit_capabilities_are_local_and_text_only(lk: LiveKitAdapter) -> None:
    c = lk.capabilities()
    assert (c.provider, c.mode) == ("livekit", "LOCAL")
    assert c.video and c.audio and c.data
    assert c.recording is False
    assert c.voice is False and "budget" in c.voice_reason


def test_simulated_adapter_says_so() -> None:
    assert SimulatedAdapter().capabilities().mode == "SIMULATED"


@pytest.mark.parametrize(
    ("role", "publish", "data"),
    [
        ("attendee", True, True),
        ("cohost", True, True),
        ("observer", False, False),
        ("ai-host", False, True),
    ],
)
def test_token_grants_follow_the_role(
    lk: LiveKitAdapter, role: str, publish: bool, data: bool
) -> None:
    c = _claims(lk.token("demo-x", "p-1", "Ana", role))
    v = c["video"]
    assert v["room"] == "demo-x" and v["roomJoin"] is True
    assert v.get("canPublish", False) is publish
    assert v.get("canPublishData", False) is data
    assert v.get("canSubscribe", False) is True
    assert c["sub"] == "p-1" and c["name"] == "Ana"
    assert c["exp"] - time.time() <= 900 + 5


def test_unknown_role_is_refused(lk: LiveKitAdapter) -> None:
    with pytest.raises(ValueError):
        lk.token("demo-x", "p-1", "Ana", "admin")


def test_simulated_adapter_records_rooms() -> None:
    s = SimulatedAdapter()
    s.ensure_room("demo-a", 5)
    s.close_room("demo-a")
    assert s.closed == ["demo-a"]
