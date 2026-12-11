import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.lead_imports import service
from app.modules.lead_imports.parsing import MAX_BYTES
from app.modules.lead_imports.schemas import DecisionIn, MappingIn
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(prefix="/leads/imports", tags=["lead-imports"])
Importer = Annotated[TenantContext, Depends(require_permission("lead.import"))]


@router.post("", status_code=201)
async def upload(
    ctx: Importer,
    db: DbDep,
    file: Annotated[UploadFile, File()],
    business_id: Annotated[uuid.UUID | None, Form()] = None,
) -> dict[str, Any]:
    data = await file.read(MAX_BYTES + 1)
    out = service.create_import(db, ctx, data, file.filename or "leads.csv", business_id)
    return ok(out.model_dump(mode="json"))


@router.get("")
def list_imports(ctx: Importer, db: DbDep) -> dict[str, Any]:
    return ok([i.model_dump(mode="json") for i in service.list_imports(db, ctx.tenant_id)])


@router.get("/{import_id}")
def get_import(import_id: uuid.UUID, ctx: Importer, db: DbDep) -> dict[str, Any]:
    return ok(service.get_import(db, ctx.tenant_id, import_id).model_dump(mode="json"))


@router.put("/{import_id}/mapping")
def set_mapping(import_id: uuid.UUID, body: MappingIn, ctx: Importer, db: DbDep) -> dict[str, Any]:
    return ok(service.set_mapping(db, ctx, import_id, body.mapping).model_dump(mode="json"))


@router.get("/{import_id}/rows")
def list_rows(
    import_id: uuid.UUID,
    ctx: Importer,
    db: DbDep,
    outcome: str | None = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 200,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    rows = service.list_rows(db, ctx.tenant_id, import_id, outcome, limit, offset)
    return ok([r.model_dump(mode="json") for r in rows])


@router.patch("/{import_id}/rows/{row_no}")
def decide_row(
    import_id: uuid.UUID, row_no: int, body: DecisionIn, ctx: Importer, db: DbDep
) -> dict[str, Any]:
    out = service.decide_row(db, ctx, import_id, row_no, body.decision)
    return ok(out.model_dump(mode="json"))


@router.post("/{import_id}/decisions")
def decide_all(import_id: uuid.UUID, body: DecisionIn, ctx: Importer, db: DbDep) -> dict[str, Any]:
    """Bulk decision for every undecided possible duplicate."""
    return ok(service.decide_all(db, ctx, import_id, body.decision).model_dump(mode="json"))


@router.post("/{import_id}/commit")
def commit(import_id: uuid.UUID, ctx: Importer, db: DbDep) -> dict[str, Any]:
    return ok(service.commit(db, ctx, import_id).model_dump(mode="json"))


@router.post("/{import_id}/rollback")
def rollback(import_id: uuid.UUID, ctx: Importer, db: DbDep) -> dict[str, Any]:
    return ok(service.rollback(db, ctx, import_id).model_dump(mode="json"))


@router.post("/{import_id}/cancel")
def cancel(import_id: uuid.UUID, ctx: Importer, db: DbDep) -> dict[str, Any]:
    return ok(service.cancel(db, ctx, import_id).model_dump(mode="json"))
