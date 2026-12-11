import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

RightsBasis = Literal["owned", "licensed", "customer_provided", "public_permitted"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class SourceForm(BaseModel):
    title: Title
    rights_basis: RightsBasis
    business_id: uuid.UUID | None = None
    expires_at: datetime | None = None


class JobOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    source_version: int
    kind: str
    status: str
    stage: str | None
    attempts: int
    error_code: str | None
    started_at: datetime | None
    finished_at: datetime | None


class SourceOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    title: str
    file_type: str
    original_filename: str
    checksum: str
    size_bytes: int
    rights_basis: str
    scan_mode: str
    status: str
    version: int
    approved_version: int | None
    approved_at: datetime | None
    expires_at: datetime | None
    processed_at: datetime | None
    error_code: str | None
    chunk_count: int
    created_at: datetime
    job: JobOut | None


class SearchIn(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    business_id: uuid.UUID | None = None
    agent_id: uuid.UUID | None = None


class ChunkOut(BaseModel):
    model_config = {"from_attributes": True}
    chunk_no: int
    page: int | None
    text: str
    suspicious: bool
    source_version: int
