import uuid
from typing import Annotated

from pydantic import BaseModel, StringConstraints

from app.core.validators import CountryCode, Timezone

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Locale = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]


class TenantCreate(BaseModel):
    name: Name
    region_code: CountryCode = "IN"
    default_timezone: Timezone = "Asia/Kolkata"
    locale: Locale = "en-IN"
    jurisdiction: CountryCode = "IN"


class TenantUpdate(BaseModel):
    """Unknown fields (including `id`) are ignored: tenant IDs are immutable."""

    name: Name | None = None
    default_timezone: Timezone | None = None
    locale: Locale | None = None
    jurisdiction: CountryCode | None = None


class TenantOut(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    region_code: str
    default_timezone: str
    locale: str
    jurisdiction: str
    role: str
    default_workspace_id: uuid.UUID | None
