import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.validators import CountryCode
from app.modules.crm import normalize

MAX_FIELD = 300
MAX_NOTES = 2000


class LeadCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: Annotated[str, Field(max_length=MAX_FIELD)]
    email: Annotated[str | None, Field(max_length=MAX_FIELD)] = None
    phone: Annotated[str | None, Field(max_length=40)] = None
    title: Annotated[str | None, Field(max_length=MAX_FIELD)] = None
    company_name: Annotated[str | None, Field(max_length=MAX_FIELD)] = None
    company_domain: Annotated[str | None, Field(max_length=MAX_FIELD)] = None
    country: CountryCode | None = None
    notes: Annotated[str | None, Field(max_length=MAX_NOTES)] = None
    business_id: uuid.UUID | None = None

    @field_validator("full_name")
    @classmethod
    def _name(cls, value: str) -> str:
        value = normalize.clean_text(value)
        if not value:
            raise ValueError("Enter the person's name.")
        return value

    @field_validator("title", "company_name", "notes")
    @classmethod
    def _optional_text(cls, value: str | None) -> str | None:
        return normalize.clean_text(value) or None if value is not None else None

    @field_validator("email")
    @classmethod
    def _email(cls, value: str | None) -> str | None:
        return normalize.email(value)

    @field_validator("company_domain")
    @classmethod
    def _domain(cls, value: str | None) -> str | None:
        return normalize.domain(value)

    @model_validator(mode="after")
    def _contact_method(self) -> "LeadCreate":
        if not self.email and not (self.phone or "").strip():
            raise ValueError("Give an email address or a phone number.")
        return self


class LeadUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage_code: str | None = None
    owner_id: uuid.UUID | None = None


class StageOut(BaseModel):
    code: str
    label: str


class PipelineStageOut(StageOut):
    id: uuid.UUID
    order_no: int
    is_terminal: bool


class CompanyOut(BaseModel):
    id: uuid.UUID
    name: str
    domain: str | None
    country: str | None


class ContactOut(BaseModel):
    id: uuid.UUID
    full_name: str
    email: str | None
    phone: str | None
    title: str | None
    country: str | None
    company_id: uuid.UUID | None


class SourceOut(BaseModel):
    id: uuid.UUID
    source_type: str
    provider: str
    collected_at: datetime
    provenance: dict[str, Any]


class LatestScoreOut(BaseModel):
    id: uuid.UUID
    score: int
    scale: int
    confidence: float
    result: str
    effective_result: str
    rule_version: int
    # Only computed on single-lead reads; None in lists.
    evidence_changed: bool | None = None
    created_at: datetime


class LeadOut(BaseModel):
    id: uuid.UUID
    business_id: uuid.UUID | None
    stage: StageOut
    owner_id: uuid.UUID | None
    owner_name: str | None
    jurisdiction: str | None
    contact: ContactOut
    company: CompanyOut | None
    source: SourceOut
    source_ref: str | None
    latest_score: LatestScoreOut | None = None
    suppressed: bool = False  # P7: the contact opted out (shown on lead detail)
    created_at: datetime
    updated_at: datetime


class ActivityOut(BaseModel):
    id: uuid.UUID
    activity_type: str
    actor_type: str
    actor_id: uuid.UUID | None
    occurred_at: datetime
    summary: str
    ref_id: uuid.UUID | None
    details: dict[str, Any]
