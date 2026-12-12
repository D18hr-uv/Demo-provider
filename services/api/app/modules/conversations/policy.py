"""P7-04 deterministic outbound send policy. Pure: no I/O. Evaluated before every message and
re-checked by the dispatcher immediately before the external effect.

Agents additionally pass the P6 governance gate (grants, autonomy, approvals); a person with
``conversation.send`` is the approver of their own message.
"""

from dataclasses import dataclass, field
from typing import Literal

SEND_POLICY_VERSION = "comms-2026.12-p7"
SUPPORTED_MODES = ("LOCAL", "SIMULATED")


@dataclass(frozen=True)
class SendInputs:
    channel: str
    mode: str
    has_address: bool
    suppressed: bool
    emergency_stop: bool
    sender_type: str
    taken_over: bool = False  # a person took the conversation over, or it is closed


@dataclass(frozen=True)
class SendDecision:
    outcome: Literal["ALLOW", "DENY"]
    reason_codes: list[str] = field(default_factory=list)
    policy_version: str = SEND_POLICY_VERSION

    def as_json(self) -> dict[str, object]:
        return {
            "outcome": self.outcome,
            "reason_codes": self.reason_codes,
            "policy_version": self.policy_version,
        }


def evaluate_send(i: SendInputs) -> SendDecision:
    if not i.has_address:
        return SendDecision("DENY", ["MISSING_ADDRESS"])
    if i.suppressed:
        return SendDecision("DENY", ["SUPPRESSED"])
    if i.sender_type == "agent" and i.taken_over:
        return SendDecision("DENY", ["TAKEN_OVER"])
    if i.emergency_stop and i.sender_type == "agent":
        return SendDecision("DENY", ["KILL_SWITCH"])
    if i.mode not in SUPPORTED_MODES:
        return SendDecision("DENY", ["UNSUPPORTED_CHANNEL"])
    return SendDecision("ALLOW", ["POLICY_PASS"])


REASON_TEXT = {
    "MISSING_ADDRESS": "This contact has no address for this channel.",
    "SUPPRESSED": "This person opted out. Nothing will be sent.",
    "KILL_SWITCH": "The emergency stop is on: agents cannot send.",
    "TAKEN_OVER": "A person has taken this conversation over: the AI agent will not send.",
    "UNSUPPORTED_CHANNEL": "This channel is not available in the prototype.",
}
