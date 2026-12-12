"""Deterministic policy evaluation (FR-GOV-001/003). Pure: no I/O, no model calls.

Order follows the compendium's evaluate_action: deny first, approval next, allow last.
Fails closed when a required input is missing.
"""

import hashlib
import json
from dataclasses import dataclass, field
from typing import Literal

from app.modules.tools.manifest import ToolSpec

POLICY_VERSION = "gov-2026.12-p7"
Outcome = Literal["ALLOW", "DENY", "REQUIRE_APPROVAL"]
PRESETS = ("assistant", "supervised", "autonomous", "advanced")


@dataclass(frozen=True)
class PolicyInputs:
    agent_status: str
    autonomy_preset: str
    tool_name: str
    tool: ToolSpec | None
    grant_scopes: list[str] | None  # None = tool not granted
    requested_scopes: list[str] = field(default_factory=list)
    emergency_stop: bool = False
    suppressed: bool = False  # the recipient opted out (P7-07)

    def inputs_hash(self) -> str:
        canonical = json.dumps(
            {
                "policy_version": POLICY_VERSION,
                "agent_status": self.agent_status,
                "autonomy_preset": self.autonomy_preset,
                "tool_name": self.tool_name,
                "tool_version": self.tool.version if self.tool else None,
                "risk_class": self.tool.risk_class if self.tool else None,
                "grant_scopes": sorted(self.grant_scopes)
                if self.grant_scopes is not None
                else None,
                "requested_scopes": sorted(self.requested_scopes),
                "emergency_stop": self.emergency_stop,
                "suppressed": self.suppressed,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode()).hexdigest()


@dataclass(frozen=True)
class Decision:
    outcome: Outcome
    reason_codes: list[str]
    policy_version: str = POLICY_VERSION


def _deny(code: str) -> Decision:
    return Decision("DENY", [code])


def evaluate(inputs: PolicyInputs) -> Decision:
    if not inputs.agent_status or inputs.autonomy_preset not in PRESETS or not inputs.tool_name:
        return _deny("MISSING_POLICY_INPUT")
    # Tenant emergency stop: no side effects at all, read-only access continues (spec line 497).
    if inputs.emergency_stop and inputs.tool is not None and inputs.tool.side_effect:
        return _deny("KILL_SWITCH")
    # Opt-out beats every preset and approval: nothing contacts a suppressed person (J-05).
    if inputs.suppressed and inputs.tool is not None and inputs.tool.side_effect:
        return _deny("SUPPRESSED")
    if inputs.agent_status != "active":
        return _deny("AGENT_NOT_ACTIVE")
    if inputs.tool is None:
        return _deny("UNKNOWN_TOOL")
    if inputs.grant_scopes is None:
        return _deny("TOOL_NOT_GRANTED")
    needed = set(inputs.requested_scopes or inputs.tool.scopes)
    if not needed <= set(inputs.grant_scopes):
        return _deny("SCOPE_NOT_GRANTED")

    risk = inputs.tool.risk_class
    if risk == "read_only":
        needs_approval = False
    elif risk == "internal_write":
        needs_approval = inputs.autonomy_preset == "assistant"
    else:  # external_side_effect
        needs_approval = inputs.autonomy_preset not in ("autonomous", "advanced")
    if needs_approval:
        return Decision("REQUIRE_APPROVAL", ["APPROVAL_REQUIRED"])
    return Decision("ALLOW", ["POLICY_PASS"])
