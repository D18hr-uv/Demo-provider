"""Code-defined tool manifest (tool execution contract). Agents get tools only via grants."""

from dataclasses import dataclass
from typing import Literal

RiskClass = Literal["read_only", "internal_write", "external_side_effect"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    version: str
    description: str
    risk_class: RiskClass
    scopes: tuple[str, ...]
    provider_modes: tuple[str, ...] = ("LOCAL_REAL",)

    @property
    def side_effect(self) -> bool:
        return self.risk_class != "read_only"


_SPECS = (
    ToolSpec(
        "knowledge.search",
        "1",
        "Search approved business knowledge, products and claims.",
        "read_only",
        ("knowledge:read",),
    ),
    ToolSpec("lead.read", "1", "Read lead and company records.", "read_only", ("lead:read",)),
    ToolSpec(
        "crm.note.create",
        "1",
        "Add a note to a lead or deal in the CRM.",
        "internal_write",
        ("crm:write",),
    ),
    ToolSpec(
        "email.send",
        "1",
        "Send an email to a prospect.",
        "external_side_effect",
        ("email:send",),
        ("LOCAL_REAL", "SIMULATED"),
    ),
    ToolSpec(
        "meeting.book",
        "1",
        "Book a meeting on a calendar and invite a prospect.",
        "external_side_effect",
        ("calendar:write",),
        ("SIMULATED",),
    ),
)

TOOLS: dict[str, ToolSpec] = {t.name: t for t in _SPECS}


def get_tool(name: str) -> ToolSpec | None:
    return TOOLS.get(name)
