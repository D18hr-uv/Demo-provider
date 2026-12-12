"""P7-04 deterministic send policy: evaluated before every outbound message."""

from app.modules.conversations.policy import SEND_POLICY_VERSION, SendInputs, evaluate_send


def _in(**kw: object) -> SendInputs:
    base: dict[str, object] = {
        "channel": "email",
        "mode": "LOCAL",
        "has_address": True,
        "suppressed": False,
        "emergency_stop": False,
        "sender_type": "human",
    }
    return SendInputs(**{**base, **kw})  # type: ignore[arg-type]


def test_human_send_allowed() -> None:
    d = evaluate_send(_in())
    assert (d.outcome, d.reason_codes, d.policy_version) == (
        "ALLOW",
        ["POLICY_PASS"],
        SEND_POLICY_VERSION,
    )


def test_suppressed_denied() -> None:
    assert evaluate_send(_in(suppressed=True)).reason_codes == ["SUPPRESSED"]


def test_missing_address_denied_first() -> None:
    d = evaluate_send(_in(has_address=False, suppressed=True))
    assert (d.outcome, d.reason_codes) == ("DENY", ["MISSING_ADDRESS"])


def test_agent_send_denied_by_kill_switch() -> None:
    d = evaluate_send(_in(sender_type="agent", emergency_stop=True))
    assert (d.outcome, d.reason_codes) == ("DENY", ["KILL_SWITCH"])


def test_human_send_not_blocked_by_agent_kill_switch() -> None:
    assert evaluate_send(_in(emergency_stop=True)).outcome == "ALLOW"


def test_unknown_mode_denied() -> None:
    assert evaluate_send(_in(mode="LIVE")).reason_codes == ["UNSUPPORTED_CHANNEL"]


def test_agent_denied_after_takeover_but_person_allowed() -> None:
    assert evaluate_send(_in(sender_type="agent", taken_over=True)).reason_codes == ["TAKEN_OVER"]
    assert evaluate_send(_in(taken_over=True)).outcome == "ALLOW"
