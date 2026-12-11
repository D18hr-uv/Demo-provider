"""Code-defined tool manifest (tool execution contract). Agents get tools only via grants."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

RiskClass = Literal["read_only", "internal_write", "external_side_effect"]


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _text(max_length: int) -> type[str]:
    return Annotated[  # type: ignore[return-value]
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=max_length)
    ]


class KnowledgeSearchIn(_In):
    query: _text(300)  # type: ignore[valid-type]


class LeadReadIn(_In):
    lead_id: uuid.UUID


class NoteIn(_In):
    lead_id: uuid.UUID
    body: _text(2000)  # type: ignore[valid-type]


class EmailIn(_In):
    lead_id: uuid.UUID
    to: EmailStr
    subject: _text(200)  # type: ignore[valid-type]
    body: _text(5000)  # type: ignore[valid-type]


class MeetingIn(_In):
    lead_id: uuid.UUID
    starts_at: datetime
    duration_min: int = Field(ge=15, le=120)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    version: str
    description: str
    risk_class: RiskClass
    scopes: tuple[str, ...]
    provider_modes: tuple[str, ...] = ("LOCAL_REAL",)
    input_model: type[BaseModel] = _In
    timeout_s: int = 30
    idempotent: bool = True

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
        input_model=KnowledgeSearchIn,
    ),
    ToolSpec(
        "lead.read",
        "1",
        "Read lead and company records.",
        "read_only",
        ("lead:read",),
        input_model=LeadReadIn,
    ),
    ToolSpec(
        "crm.note.create",
        "1",
        "Add a note to a lead or deal in the CRM.",
        "internal_write",
        ("crm:write",),
        input_model=NoteIn,
    ),
    ToolSpec(
        "email.send",
        "1",
        "Send an email to a prospect.",
        "external_side_effect",
        ("email:send",),
        ("LOCAL_REAL", "SIMULATED"),
        input_model=EmailIn,
    ),
    ToolSpec(
        "meeting.book",
        "1",
        "Book a meeting on a calendar and invite a prospect.",
        "external_side_effect",
        ("calendar:write",),
        ("SIMULATED",),
        input_model=MeetingIn,
    ),
)

TOOLS: dict[str, ToolSpec] = {t.name: t for t in _SPECS}


def get_tool(name: str) -> ToolSpec | None:
    return TOOLS.get(name)
