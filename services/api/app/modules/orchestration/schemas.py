import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel


class RunStart(BaseModel):
    lead_id: uuid.UUID


class StepOut(BaseModel):
    seq: int
    kind: str
    tool_name: str | None
    summary: str
    data: dict[str, Any]
    decision_id: uuid.UUID | None
    created_at: datetime


class RunOut(BaseModel):
    id: uuid.UUID
    agent_id: uuid.UUID
    agent_name: str
    agent_version: int
    prompt_version: str
    model_version: str
    lead_id: uuid.UUID | None
    lead_name: str | None
    goal: str
    status: str
    cursor: int
    step_budget: int
    steps_used: int
    error_code: str | None
    pause_reason: str | None
    created_at: datetime
    started_at: datetime | None
    ended_at: datetime | None
    steps: list[StepOut]
    pending_approval: dict[str, Any] | None


class ApproveIn(BaseModel):
    payload_hash: str
    reason: str | None = None


class RejectIn(BaseModel):
    reason: str


class ReviseIn(BaseModel):
    changes: dict[str, Any]


class EmergencyStopIn(BaseModel):
    active: bool
    reason: str
