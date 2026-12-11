"""Catalog use cases (FR-BIZ-002): products, dated price facts, claims, current facts."""

import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.businesses import repository as business_repository
from app.modules.catalog import repository
from app.modules.catalog.models import Claim, PriceFact, ProductService
from app.modules.catalog.rules import current_price, is_current
from app.modules.catalog.schemas import (
    BusinessFacts,
    ClaimCreate,
    ClaimOut,
    ClaimUpdate,
    PriceCreate,
    PriceOut,
    ProductCreate,
    ProductFacts,
    ProductOut,
    ProductUpdate,
)


def _require_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> None:
    if business_repository.get_for_tenant(db, tenant_id, business_id) is None:
        raise not_found()


def _require_product(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> ProductService:
    product = repository.get_product(db, tenant_id, product_id)
    if product is None:
        raise not_found()
    return product


def create_product(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID, data: ProductCreate
) -> ProductOut:
    _require_business(db, tenant_id, business_id)
    product = ProductService(tenant_id=tenant_id, business_id=business_id, **data.model_dump())
    repository.add(db, product)
    return ProductOut.model_validate(product)


def list_products(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> list[ProductOut]:
    _require_business(db, tenant_id, business_id)
    return [
        ProductOut.model_validate(p)
        for p in repository.products_for_business(db, tenant_id, business_id)
    ]


def get_product(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> ProductOut:
    return ProductOut.model_validate(_require_product(db, tenant_id, product_id))


def update_product(
    db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, data: ProductUpdate
) -> ProductOut:
    product = _require_product(db, tenant_id, product_id)
    for field, value in data.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(product, field, value)
    db.flush()
    db.refresh(product)
    return ProductOut.model_validate(product)


def add_price(
    db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID, data: PriceCreate
) -> PriceOut:
    _require_product(db, tenant_id, product_id)
    price = PriceFact(tenant_id=tenant_id, product_id=product_id, **data.model_dump())
    repository.add(db, price)
    return PriceOut.model_validate(price)


def list_prices(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> list[PriceOut]:
    _require_product(db, tenant_id, product_id)
    return [
        PriceOut.model_validate(p)
        for p in repository.prices_for_products(db, tenant_id, [product_id])
    ]


def create_claim(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID, data: ClaimCreate
) -> ClaimOut:
    _require_business(db, tenant_id, business_id)
    if data.product_id is not None:
        product = _require_product(db, tenant_id, data.product_id)
        if product.business_id != business_id:
            raise not_found()
    claim = Claim(tenant_id=tenant_id, business_id=business_id, **data.model_dump())
    repository.add(db, claim)
    return ClaimOut.model_validate(claim)


def list_claims(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> list[ClaimOut]:
    _require_business(db, tenant_id, business_id)
    return [
        ClaimOut.model_validate(c)
        for c in repository.claims_for_business(db, tenant_id, business_id)
    ]


def update_claim(
    db: Session, tenant_id: uuid.UUID, claim_id: uuid.UUID, data: ClaimUpdate
) -> ClaimOut:
    claim = repository.get_claim(db, tenant_id, claim_id)
    if claim is None:
        raise not_found()
    if data.valid_to is not None and data.valid_to < claim.valid_from:
        raise AppError(
            "VALIDATION_ERROR",
            "The request is invalid.",
            422,
            [
                {
                    "code": "VALUE_ERROR",
                    "field": "valid_to",
                    "message": f"valid_to must be on or after valid_from ({claim.valid_from}).",
                }
            ],
        )
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(claim, field, value)
    db.flush()
    db.refresh(claim)
    return ClaimOut.model_validate(claim)


def business_facts(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID, on: date
) -> BusinessFacts:
    """What an agent may treat as current fact on a given date (EP-03)."""
    _require_business(db, tenant_id, business_id)
    products = [
        p
        for p in repository.products_for_business(db, tenant_id, business_id)
        if p.status == "active"
    ]
    prices = repository.prices_for_products(db, tenant_id, [p.id for p in products])
    facts = []
    for p in products:
        price = current_price([x for x in prices if x.product_id == p.id], on)
        facts.append(
            ProductFacts(
                id=p.id,
                name=p.name,
                kind=p.kind,
                current_price=PriceOut.model_validate(price) if price else None,
                pricing_status="CURRENT" if price else "MISSING",
            )
        )
    claims = repository.claims_for_business(db, tenant_id, business_id)
    live = [c for c in claims if c.status == "active" and is_current(c.valid_from, c.valid_to, on)]
    return BusinessFacts(
        as_of=on,
        products=facts,
        usable_claims=[ClaimOut.model_validate(c) for c in live if c.kind == "approved"],
        prohibited_claims=[ClaimOut.model_validate(c) for c in live if c.kind == "prohibited"],
    )
