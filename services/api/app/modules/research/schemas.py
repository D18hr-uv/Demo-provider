import uuid
from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class ResearchItemOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID | None
    fact_key: str
    value: Any
    excerpt: str | None
    source_class: str
    provider: str
    adapter_version: str
    source_uri: str
    observed_at: date | None
    retrieved_at: datetime
    expires_at: datetime
    confidence: float
    extraction_method: str
    rights_basis: str
    status: str
    reviewed_by: uuid.UUID | None
    reviewed_at: datetime | None
    simulated: bool


class AdapterResult(BaseModel):
    name: str
    version: str
    status: Literal["completed", "failed"]
    facts: int
    dropped: int
    withdrawn: int
    error_code: str | None


class ResearchRunOut(BaseModel):
    id: uuid.UUID
    status: str
    adapters: list[AdapterResult]
    requested_by: uuid.UUID | None
    started_at: datetime
    finished_at: datetime | None


class ResearchOut(BaseModel):
    runs: list[ResearchRunOut]
    items: list[ResearchItemOut]


class ItemReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["verified", "rejected"]
