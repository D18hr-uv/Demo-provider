import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query

from app.core.envelope import ok
from app.modules.catalog import service
from app.modules.catalog.schemas import (
    ClaimCreate,
    ClaimUpdate,
    PriceCreate,
    ProductCreate,
    ProductUpdate,
)
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["catalog"])
Reader = Annotated[TenantContext, Depends(require_permission("catalog.read"))]
Writer = Annotated[TenantContext, Depends(require_permission("catalog.write"))]


def _dump(obj: Any) -> Any:
    if isinstance(obj, list):
        return [o.model_dump(mode="json") for o in obj]
    return obj.model_dump(mode="json")


@router.post("/businesses/{business_id}/products", status_code=201)
def create_product(
    business_id: uuid.UUID, body: ProductCreate, ctx: Writer, db: DbDep
) -> dict[str, Any]:
    return ok(_dump(service.create_product(db, ctx.tenant_id, business_id, body)))


@router.get("/businesses/{business_id}/products")
def list_products(business_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(_dump(service.list_products(db, ctx.tenant_id, business_id)))


@router.get("/products/{product_id}")
def get_product(product_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(_dump(service.get_product(db, ctx.tenant_id, product_id)))


@router.patch("/products/{product_id}")
def update_product(
    product_id: uuid.UUID, body: ProductUpdate, ctx: Writer, db: DbDep
) -> dict[str, Any]:
    return ok(_dump(service.update_product(db, ctx.tenant_id, product_id, body)))


@router.post("/products/{product_id}/prices", status_code=201)
def add_price(product_id: uuid.UUID, body: PriceCreate, ctx: Writer, db: DbDep) -> dict[str, Any]:
    return ok(_dump(service.add_price(db, ctx.tenant_id, product_id, body)))


@router.get("/products/{product_id}/prices")
def list_prices(product_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(_dump(service.list_prices(db, ctx.tenant_id, product_id)))


@router.post("/businesses/{business_id}/claims", status_code=201)
def create_claim(
    business_id: uuid.UUID, body: ClaimCreate, ctx: Writer, db: DbDep
) -> dict[str, Any]:
    return ok(_dump(service.create_claim(db, ctx.tenant_id, business_id, body)))


@router.get("/businesses/{business_id}/claims")
def list_claims(business_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(_dump(service.list_claims(db, ctx.tenant_id, business_id)))


@router.patch("/claims/{claim_id}")
def update_claim(claim_id: uuid.UUID, body: ClaimUpdate, ctx: Writer, db: DbDep) -> dict[str, Any]:
    return ok(_dump(service.update_claim(db, ctx.tenant_id, claim_id, body)))


@router.get("/businesses/{business_id}/facts")
def business_facts(
    business_id: uuid.UUID,
    ctx: Reader,
    db: DbDep,
    on: Annotated[date | None, Query()] = None,
) -> dict[str, Any]:
    return ok(_dump(service.business_facts(db, ctx.tenant_id, business_id, on or date.today())))
