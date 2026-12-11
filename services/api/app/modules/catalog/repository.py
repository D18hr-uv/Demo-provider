"""Every query is scoped by tenant_id."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.catalog.models import Claim, PriceFact, ProductService


def get_product(db: Session, tenant_id: uuid.UUID, product_id: uuid.UUID) -> ProductService | None:
    return db.scalar(
        select(ProductService).where(
            ProductService.tenant_id == tenant_id, ProductService.id == product_id
        )
    )


def products_for_business(
    db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID
) -> list[ProductService]:
    return list(
        db.scalars(
            select(ProductService)
            .where(ProductService.tenant_id == tenant_id, ProductService.business_id == business_id)
            .order_by(ProductService.name, ProductService.id)
        )
    )


def prices_for_products(
    db: Session, tenant_id: uuid.UUID, product_ids: list[uuid.UUID]
) -> list[PriceFact]:
    if not product_ids:
        return []
    return list(
        db.scalars(
            select(PriceFact)
            .where(PriceFact.tenant_id == tenant_id, PriceFact.product_id.in_(product_ids))
            .order_by(PriceFact.valid_from.desc(), PriceFact.id)
        )
    )


def get_claim(db: Session, tenant_id: uuid.UUID, claim_id: uuid.UUID) -> Claim | None:
    return db.scalar(select(Claim).where(Claim.tenant_id == tenant_id, Claim.id == claim_id))


def claims_for_business(db: Session, tenant_id: uuid.UUID, business_id: uuid.UUID) -> list[Claim]:
    return list(
        db.scalars(
            select(Claim)
            .where(Claim.tenant_id == tenant_id, Claim.business_id == business_id)
            .order_by(Claim.created_at, Claim.id)
        )
    )


def add(db: Session, obj: object) -> None:
    db.add(obj)
    db.flush()
    db.refresh(obj)
