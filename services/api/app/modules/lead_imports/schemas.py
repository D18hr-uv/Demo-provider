import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class MappingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mapping: dict[str, str]


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["create", "skip"]


class ImportOut(BaseModel):
    id: uuid.UUID
    status: str
    filename: str
    business_id: uuid.UUID | None
    row_count: int
    headers: list[str]
    mapping: dict[str, str]
    suggested_mapping: dict[str, str]
    warnings: list[dict[str, str]]
    summary: dict[str, int]
    sample_rows: list[dict[str, str]]
    source_id: uuid.UUID | None
    created_at: datetime
    committed_at: datetime | None


class RowOut(BaseModel):
    row_no: int
    outcome: str
    raw: dict[str, str]
    values: dict[str, Any]
    errors: list[dict[str, str]]
    match: dict[str, Any] | None
    decision: str | None
    formula_like: bool
    result: str | None
    lead_id: uuid.UUID | None
