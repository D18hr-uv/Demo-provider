"""P2-04: code-defined tool manifest with risk classes."""

from app.modules.tools.manifest import TOOLS, get_tool


def test_initial_tools_and_risk_classes() -> None:
    assert {n: t.risk_class for n, t in TOOLS.items()} == {
        "knowledge.search": "read_only",
        "lead.read": "read_only",
        "crm.note.create": "internal_write",
        "email.send": "external_side_effect",
        "meeting.book": "external_side_effect",
    }


def test_every_tool_declares_scopes_and_version() -> None:
    for tool in TOOLS.values():
        assert tool.scopes and tool.version and tool.description
        assert tool.side_effect == (tool.risk_class != "read_only")


def test_unknown_tool() -> None:
    assert get_tool("shell.exec") is None
