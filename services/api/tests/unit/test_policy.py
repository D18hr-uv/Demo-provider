"""FR-GOV-001/003: deterministic policy decisions with reason codes."""

import pytest

from app.modules.governance.policy import POLICY_VERSION, PolicyInputs, evaluate
from app.modules.tools.manifest import get_tool

READ = get_tool("knowledge.search")
WRITE = get_tool("crm.note.create")
SEND = get_tool("email.send")


def _in(**kw):  # type: ignore[no-untyped-def]
    base = dict(
        agent_status="active",
        autonomy_preset="assistant",
        tool_name="knowledge.search",
        tool=READ,
        grant_scopes=["knowledge:read"],
        requested_scopes=[],
    )
    base.update(kw)
    return PolicyInputs(**base)


@pytest.mark.parametrize(
    ("tool", "scopes", "preset", "outcome"),
    [
        (READ, ["knowledge:read"], "assistant", "ALLOW"),
        (WRITE, ["crm:write"], "assistant", "REQUIRE_APPROVAL"),
        (WRITE, ["crm:write"], "supervised", "ALLOW"),
        (SEND, ["email:send"], "assistant", "REQUIRE_APPROVAL"),
        (SEND, ["email:send"], "supervised", "REQUIRE_APPROVAL"),
        (SEND, ["email:send"], "autonomous", "ALLOW"),
        (SEND, ["email:send"], "advanced", "ALLOW"),
    ],
)
def test_preset_by_risk_class(tool, scopes, preset, outcome) -> None:  # type: ignore[no-untyped-def]
    d = evaluate(_in(tool=tool, tool_name=tool.name, grant_scopes=scopes, autonomy_preset=preset))
    assert d.outcome == outcome
    assert d.reason_codes == ["POLICY_PASS" if outcome == "ALLOW" else "APPROVAL_REQUIRED"]
    assert d.policy_version == POLICY_VERSION


def test_paused_agent_denied_before_anything_else() -> None:
    d = evaluate(_in(agent_status="paused", tool=None, tool_name="shell.exec", grant_scopes=None))
    assert (d.outcome, d.reason_codes) == ("DENY", ["AGENT_NOT_ACTIVE"])


def test_draft_agent_denied() -> None:
    assert evaluate(_in(agent_status="draft")).reason_codes == ["AGENT_NOT_ACTIVE"]


def test_unknown_tool() -> None:
    d = evaluate(_in(tool=None, tool_name="shell.exec", grant_scopes=None))
    assert (d.outcome, d.reason_codes) == ("DENY", ["UNKNOWN_TOOL"])


def test_not_granted() -> None:
    d = evaluate(_in(tool=SEND, tool_name="email.send", grant_scopes=None))
    assert (d.outcome, d.reason_codes) == ("DENY", ["TOOL_NOT_GRANTED"])


def test_scope_not_granted() -> None:
    d = evaluate(
        _in(tool=SEND, tool_name="email.send", grant_scopes=[], requested_scopes=["email:send"])
    )
    assert (d.outcome, d.reason_codes) == ("DENY", ["SCOPE_NOT_GRANTED"])


def test_missing_input_fails_closed() -> None:
    d = evaluate(_in(autonomy_preset=""))
    assert (d.outcome, d.reason_codes) == ("DENY", ["MISSING_POLICY_INPUT"])


def test_inputs_hash_is_stable_and_sensitive() -> None:
    a, b = _in(), _in()
    assert a.inputs_hash() == b.inputs_hash()
    assert _in(requested_scopes=["knowledge:read"]).inputs_hash() != a.inputs_hash()


def test_policy_version_is_p7() -> None:
    assert POLICY_VERSION == "gov-2026.12-p7"


def test_policy_denies_suppressed_recipient() -> None:
    d = evaluate(
        _in(
            tool=SEND,
            tool_name="email.send",
            grant_scopes=["email:send"],
            autonomy_preset="advanced",
            suppressed=True,
        )
    )
    assert (d.outcome, d.reason_codes) == ("DENY", ["SUPPRESSED"])


def test_suppression_does_not_block_read_only() -> None:
    assert evaluate(_in(suppressed=True)).outcome == "ALLOW"


@pytest.mark.parametrize(
    ("tool", "preset"),
    [("email.send", "advanced"), ("crm.note.create", "autonomous"), ("meeting.book", "advanced")],
)
def test_kill_switch_denies_side_effects_only(tool: str, preset: str) -> None:
    spec = get_tool(tool)
    assert spec is not None
    d = evaluate(
        _in(
            tool_name=tool,
            tool=spec,
            grant_scopes=list(spec.scopes),
            autonomy_preset=preset,
            emergency_stop=True,
        )
    )
    assert (d.outcome, d.reason_codes) == ("DENY", ["KILL_SWITCH"])


def test_kill_switch_keeps_read_only_access() -> None:
    spec = get_tool("knowledge.search")
    assert spec is not None
    d = evaluate(
        _in(
            tool_name="knowledge.search",
            tool=spec,
            grant_scopes=list(spec.scopes),
            emergency_stop=True,
        )
    )
    assert d.outcome == "ALLOW"


def test_kill_switch_changes_inputs_hash() -> None:
    assert _in(emergency_stop=True).inputs_hash() != _in(emergency_stop=False).inputs_hash()
