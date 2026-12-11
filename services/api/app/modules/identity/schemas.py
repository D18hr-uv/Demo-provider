import uuid
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.core.validators import Email

DisplayName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class RegisterIn(BaseModel):
    email: Email
    password: str = Field(min_length=10, max_length=256)
    display_name: DisplayName


class LoginIn(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=256)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    display_name: str


class MembershipOut(BaseModel):
    tenant_id: uuid.UUID
    tenant_name: str
    role: str
