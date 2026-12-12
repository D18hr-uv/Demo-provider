"""P7-02/P7-08 channel adapter contract: explicit provider modes, simulated never sends."""

import socket

import pytest

from app.adapters.channels import (
    CHANNEL_MODES,
    AdapterError,
    OutboundMessage,
    SimulatedAdapter,
    SmtpEmailAdapter,
    message_id_for,
)


def _msg(channel: str = "whatsapp") -> OutboundMessage:
    return OutboundMessage(
        channel=channel,
        to="+919800000000",
        subject=None,
        body="Hello",
        message_id="<abc@aisw.local>",
        from_name="Northstar",
        reply_to="reply+t@replies.aisw.local",
    )


def test_channel_modes_are_explicit() -> None:
    assert set(CHANNEL_MODES) == {"email", "webchat", "whatsapp", "sms", "linkedin", "voice"}
    assert set(CHANNEL_MODES.values()) <= {"LIVE", "SANDBOX", "SIMULATED", "LOCAL"}
    assert {c for c, m in CHANNEL_MODES.items() if m == "LOCAL"} == {"email", "webchat"}


def test_simulated_adapter_never_uses_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(*a: object, **k: object) -> None:
        raise AssertionError("network used")

    monkeypatch.setattr(socket, "create_connection", boom)
    adapter = SimulatedAdapter("whatsapp")
    result = adapter.send(_msg())
    assert adapter.mode == "SIMULATED"
    assert result.status == "simulated"
    assert result.provider_ref == "sim-whatsapp-abc@aisw.local"
    assert adapter.find("<abc@aisw.local>") is False


def test_smtp_adapter_unreachable_raises_adapter_error() -> None:
    adapter = SmtpEmailAdapter("127.0.0.1", 1, "http://127.0.0.1:1")
    with pytest.raises(AdapterError):
        adapter.send(_msg("email"))
    with pytest.raises(AdapterError):
        adapter.find("<abc@aisw.local>")


def test_message_id_is_deterministic() -> None:
    assert message_id_for("1234", "aisw.local") == "<1234@aisw.local>"
