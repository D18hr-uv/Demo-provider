import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints, field_validator, model_validator

from app.core.validators import CountryCode, Email, Timezone, WebsiteUrl


def _text(max_length: int, min_length: int = 0) -> object:
    return StringConstraints(strip_whitespace=True, min_length=min_length, max_length=max_length)


DisplayName = Annotated[str, _text(120, 1)]
Industry = Annotated[str, _text(80, 1)]
Language = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]
Status = Literal["draft", "active"]
REQUIRED_FIELDS = ("display_name", "industry", "country", "timezone", "language", "status")


class _BusinessFields(BaseModel):
    legal_name: Annotated[str, _text(200)] | None = None
    website: WebsiteUrl | None = None
    description: Annotated[str, _text(2000)] | None = None
    sales_objective: Annotated[str, _text(500)] | None = None
    sender_name: Annotated[str, _text(120)] | None = None
    sender_email: Email | None = None


class BusinessCreate(_BusinessFields):
    """FR-BIZ-001 business identity."""

    display_name: DisplayName
    industry: Industry
    country: CountryCode
    timezone: Timezone
    language: Language = "en"
    status: Status = "draft"
    workspace_id: uuid.UUID | None = None


class BusinessUpdate(_BusinessFields):
    display_name: DisplayName | None = None
    industry: Industry | None = None
    country: CountryCode | None = None
    timezone: Timezone | None = None
    language: Language | None = None
    status: Status | None = None

    @field_validator(*REQUIRED_FIELDS, mode="before")
    @classmethod
    def _required_not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field is required and cannot be cleared.")
        return value

    @model_validator(mode="after")
    def _not_empty(self) -> "BusinessUpdate":
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update.")
        return self


class BusinessOut(BaseModel):
    id: uuid.UUID
    tenant_id: uuid.UUID
    workspace_id: uuid.UUID
    display_name: str
    legal_name: str | None
    industry: str
    country: str
    timezone: str
    language: str
    website: str | None
    description: str | None
    sales_objective: str | None
    sender_name: str | None
    sender_email: str | None
    status: str
    version: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
