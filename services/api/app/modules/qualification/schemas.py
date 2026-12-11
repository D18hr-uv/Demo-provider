import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class IcpOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    version: int
    status: str
    rules: dict[str, Any]
    created_by: uuid.UUID | None
    created_at: datetime


class OverrideOut(BaseModel):
    id: uuid.UUID
    from_result: str
    result: str
    reason: str
    carried_from_score_id: uuid.UUID | None
    created_by: uuid.UUID | None
    created_at: datetime


class ScoreOut(BaseModel):
    id: uuid.UUID
    lead_id: uuid.UUID
    score: int
    scale: int
    confidence: float
    result: str
    effective_result: str
    criteria: list[dict[str, Any]]
    missing: list[dict[str, Any]]
    reason_codes: list[str]
    exclusions: list[dict[str, Any]]
    missing_potential: float
    icp_profile_id: uuid.UUID
    rule_version: int
    qualify_threshold: int | None
    engine_version: str
    as_of: date
    input_hash: str
    evidence_changed: bool
    overrides: list[OverrideOut]
    created_by: uuid.UUID | None
    created_at: datetime


class OverrideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    result: Literal["qualified", "needs_research", "not_qualified", "excluded"]
    reason: str = Field(max_length=1000)
