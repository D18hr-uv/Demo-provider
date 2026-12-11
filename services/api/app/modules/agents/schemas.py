import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator, model_validator

Role = Literal[
    "research",
    "qualification",
    "sales_strategy",
    "outreach",
    "conversation",
    "scheduling",
    "demo_host",
    "follow_up",
    "crm_assistant",
    "generalist",
]
Preset = Literal["assistant", "supervised", "autonomous", "advanced"]
Status = Literal["draft", "active", "paused"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Objective = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Disclosure = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]
NonEmptyDisclosure = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)
]
Language = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]
Scope = list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]]


class AgentCreate(BaseModel):
    name: Name
    role: Role
    objective: Objective
    business_id: uuid.UUID | None = None
    language: Language = "en"
    tone: Short | None = None
    disclosure: Disclosure | None = None
    autonomy_preset: Preset = "assistant"
    knowledge_scope: Scope = Field(default_factory=list)


REQUIRED_ON_UPDATE = (
    "name",
    "role",
    "objective",
    "language",
    "disclosure",
    "autonomy_preset",
    "knowledge_scope",
    "status",
)


class AgentUpdate(BaseModel):
    name: Name | None = None
    role: Role | None = None
    objective: Objective | None = None
    language: Language | None = None
    tone: Short | None = None
    disclosure: NonEmptyDisclosure | None = None
    autonomy_preset: Preset | None = None
    knowledge_scope: Scope | None = None
    status: Status | None = None

    @field_validator(*REQUIRED_ON_UPDATE, mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field is required and cannot be cleared.")
        return value

    @model_validator(mode="after")
    def _not_empty(self) -> "AgentUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self


class GrantOut(BaseModel):
    tool_name: str
    scopes: list[str]
    limits: dict[str, Any]


class AgentOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    name: str
    role: str
    objective: str
    language: str
    tone: str | None
    disclosure: str
    autonomy_preset: str
    knowledge_scope: list[Any]
    status: str
    prompt_version: str
    current_version: int
    grants: list[GrantOut]
    updated_at: datetime


class AgentVersionOut(BaseModel):
    model_config = {"from_attributes": True}
    version: int
    config: dict[str, Any]
    prompt_version: str
    created_by_user_id: uuid.UUID | None
    created_at: datetime


class GrantIn(BaseModel):
    tool_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
    scopes: list[str] | None = None
    limits: dict[str, Any] = Field(default_factory=dict)


class GrantsReplace(BaseModel):
    grants: list[GrantIn] = Field(max_length=50)

    @field_validator("grants")
    @classmethod
    def _known_tools_and_scopes(cls, grants: list[GrantIn]) -> list[GrantIn]:
        from app.modules.tools.manifest import get_tool

        seen: set[str] = set()
        for g in grants:
            tool = get_tool(g.tool_name)
            if tool is None:
                raise ValueError(f"Unknown tool: {g.tool_name}.")
            if g.tool_name in seen:
                raise ValueError(f"Tool listed twice: {g.tool_name}.")
            seen.add(g.tool_name)
            if g.scopes is None:
                g.scopes = list(tool.scopes)
            extra = sorted(set(g.scopes) - set(tool.scopes))
            if extra:
                raise ValueError(f"{g.tool_name} does not offer scopes: {', '.join(extra)}.")
            if not g.scopes:
                raise ValueError(f"{g.tool_name} needs at least one scope.")
        return grants
