import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Text200 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Text2000 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
DemoType = Literal["software", "api_sandbox", "media", "product_media", "education", "services"]
StepKind = Literal["welcome", "discovery", "section", "qa", "closing"]
Domain = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=253, pattern=r"^[a-z0-9.-]+$"
    ),
]


class Tools(BaseModel):
    model_config = ConfigDict(extra="forbid")
    allowed_domains: list[Domain] = Field(default_factory=list, max_length=20)
    read_only: bool = True


class Access(BaseModel):
    model_config = ConfigDict(extra="forbid")
    capacity: int = Field(default=10, ge=1, le=50)
    lobby_minutes: int = Field(default=10, ge=0, le=60)
    late_join_minutes: int = Field(default=10, ge=0, le=60)
    registration: Literal["name", "name_email"] = "name"


class Policies(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recording: bool = False
    transcription: bool = False


class Fallback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["none", "static", "human"] = "human"
    note: Text200 = ""


class DemoIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    business_id: uuid.UUID
    name: Name
    demo_type: DemoType
    duration_minutes: int = Field(default=30, ge=10, le=120)
    description: Text2000 = ""
    objective: Text2000 = ""
    audience: Text200 = ""
    locale: Annotated[str, StringConstraints(pattern=r"^[a-z]{2}(-[A-Z]{2})?$")] = "en"
    host_agent_id: uuid.UUID | None = None
    disclosure_text: Text2000 = ""
    knowledge_source_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    tools: Tools = Field(default_factory=Tools)
    access: Access = Field(default_factory=Access)
    policies: Policies = Field(default_factory=Policies)
    fallback: Fallback = Field(default_factory=Fallback)


class DemoPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int
    name: Name | None = None
    demo_type: DemoType | None = None
    duration_minutes: int | None = Field(default=None, ge=10, le=120)
    description: Text2000 | None = None
    objective: Text2000 | None = None
    audience: Text200 | None = None
    locale: Annotated[str, StringConstraints(pattern=r"^[a-z]{2}(-[A-Z]{2})?$")] | None = None
    host_agent_id: uuid.UUID | None = None
    disclosure_text: Text2000 | None = None
    knowledge_source_ids: list[uuid.UUID] | None = Field(default=None, max_length=50)
    tools: Tools | None = None
    access: Access | None = None
    policies: Policies | None = None
    fallback: Fallback | None = None


Selector = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
ActionLabel = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
Url = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class OpenAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["open"]
    url: Url
    label: ActionLabel


class ClickAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["click"]
    target: Selector
    label: ActionLabel


class FillAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["fill"]
    target: Selector
    value: Annotated[str, StringConstraints(max_length=200)]
    label: ActionLabel


class InspectAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: Literal["inspect"]
    target: Selector
    label: ActionLabel


# P10-03: the only things the AI host may do in the demo browser.
Action = Annotated[
    OpenAction | ClickAction | FillAction | InspectAction, Field(discriminator="type")
]
MAX_ACTIONS = 10


class StepConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Text2000 | None = None
    prompt: Text2000 | None = None
    asset_id: uuid.UUID | None = None
    url: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None
    actions: list[Action] = Field(default_factory=list, max_length=30)


class StepIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: StepKind
    title: Name
    config: StepConfig = Field(default_factory=StepConfig)


class StepsIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    steps: list[StepIn] = Field(min_length=1, max_length=30)
    revision: int | None = None


class PreviewIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
