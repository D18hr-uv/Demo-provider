import uuid
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    Field,
    StringConstraints,
    ValidationInfo,
    field_serializer,
    field_validator,
)

from app.core.validators import CurrencyCode

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Text2k = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]


def _window(value: date | None, info: ValidationInfo) -> date | None:
    start = info.data.get("valid_from")
    if value is not None and start is not None and value < start:
        raise ValueError("valid_to must be on or after valid_from")
    return value


class ProductCreate(BaseModel):
    name: Name
    kind: Literal["product", "service"]
    description: Text2k | None = None


class ProductUpdate(BaseModel):
    name: Name | None = None
    description: Text2k | None = None
    status: Literal["active", "retired"] | None = None


class ProductOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    business_id: uuid.UUID
    name: str
    kind: str
    description: str | None
    status: str


class PriceCreate(BaseModel):
    label: Name
    amount: Decimal = Field(ge=0, max_digits=14, decimal_places=2)
    currency: CurrencyCode
    unit: Name
    valid_from: date = Field(default_factory=date.today)
    valid_to: date | None = None

    _check_window = field_validator("valid_to")(_window)


class PriceOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    product_id: uuid.UUID
    label: str
    amount: Decimal
    currency: str
    unit: str
    valid_from: date
    valid_to: date | None

    @field_serializer("amount")
    def _amount(self, value: Decimal) -> str:
        return f"{value:.2f}"


class ClaimCreate(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
    kind: Literal["approved", "prohibited"]
    status: Literal["draft", "active", "retired"] = "draft"
    evidence: Text2k | None = Field(default=None, validate_default=True)
    product_id: uuid.UUID | None = None
    valid_from: date = Field(default_factory=date.today)
    valid_to: date | None = None

    _check_window = field_validator("valid_to")(_window)

    @field_validator("evidence")
    @classmethod
    def _evidence_for_approved(cls, value: str | None, info: ValidationInfo) -> str | None:
        if info.data.get("kind") == "approved" and not value:
            raise ValueError("Evidence is required for approved claims.")
        return value


NonEmpty2k = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


class ClaimUpdate(BaseModel):
    status: Literal["draft", "active", "retired"] | None = None
    evidence: NonEmpty2k | None = None
    valid_to: date | None = None

    @field_validator("status", "evidence", mode="before")
    @classmethod
    def _not_null(cls, value: object) -> object:
        if value is None:
            raise ValueError("This field cannot be cleared.")
        return value


class ClaimOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    business_id: uuid.UUID
    product_id: uuid.UUID | None
    text: str
    kind: str
    status: str
    evidence: str | None
    valid_from: date
    valid_to: date | None


class ProductFacts(BaseModel):
    id: uuid.UUID
    name: str
    kind: str
    current_price: PriceOut | None
    pricing_status: Literal["CURRENT", "MISSING"]


class BusinessFacts(BaseModel):
    as_of: date
    products: list[ProductFacts]
    usable_claims: list[ClaimOut]
    prohibited_claims: list[ClaimOut]
