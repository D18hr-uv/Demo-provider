import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

ToolName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class EvaluateIn(BaseModel):
    agent_id: uuid.UUID
    tool_name: ToolName
    scopes: list[Annotated[str, StringConstraints(max_length=80)]] = Field(
        default_factory=list, max_length=20
    )


class EvaluateOut(BaseModel):
    decision_id: uuid.UUID
    outcome: str
    reason_codes: list[str]
    policy_version: str
    inputs_hash: str
    agent_version: int


class DecisionOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_version: int
    tool_name: str
    risk_class: str | None
    requested_scopes: list[str]
    outcome: str
    reason_codes: list[str]
    policy_version: str
    inputs_hash: str
    actor_user_id: uuid.UUID | None
    created_at: datetime
