import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, Request, UploadFile

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.knowledge import service
from app.modules.knowledge.schemas import SearchIn, SourceForm
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(prefix="/knowledge", tags=["knowledge"])
Reader = Annotated[TenantContext, Depends(require_permission("knowledge.read"))]
Manager = Annotated[TenantContext, Depends(require_permission("knowledge.manage"))]


def schedule(request: Request, tasks: BackgroundTasks, job_id: uuid.UUID) -> None:
    """Run the job after the response (the request transaction has committed by then)."""
    runner = getattr(request.app.state, "run_knowledge_job", None)
    if runner is not None:
        tasks.add_task(runner, job_id)


@router.post("/sources", status_code=202)
async def upload_source(
    request: Request,
    tasks: BackgroundTasks,
    ctx: Manager,
    db: DbDep,
    file: Annotated[UploadFile, File()],
    form: Annotated[SourceForm, Form()],
) -> dict[str, Any]:
    settings = request.app.state.settings
    data = await file.read(settings.knowledge_max_bytes + 1)
    out, job_id = service.create_source(
        db,
        request.app.state.object_store,
        ctx.tenant_id,
        ctx.user_id,
        form,
        file.filename or "",
        data,
        settings.knowledge_max_bytes,
    )
    schedule(request, tasks, job_id)
    return ok(out.model_dump(mode="json"))


@router.get("/sources")
def list_sources(ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok([s.model_dump(mode="json") for s in service.list_sources(db, ctx.tenant_id)])


@router.get("/sources/{source_id}")
def get_source(source_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.get_source(db, ctx.tenant_id, source_id).model_dump(mode="json"))


@router.post("/sources/{source_id}/approve")
def approve_source(source_id: uuid.UUID, ctx: Manager, db: DbDep) -> dict[str, Any]:
    out = service.approve_source(db, ctx.tenant_id, source_id, ctx.user_id)
    return ok(out.model_dump(mode="json"))


@router.get("/sources/{source_id}/chunks")
def list_chunks(source_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(
        [c.model_dump(mode="json") for c in service.list_chunks(db, ctx.tenant_id, source_id)]
    )


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.get_job(db, ctx.tenant_id, job_id).model_dump(mode="json"))


@router.post("/search")
def search(body: SearchIn, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.search(db, ctx.tenant_id, ctx.user_id, body).model_dump(mode="json"))


@router.post("/sources/{source_id}/versions", status_code=202)
async def new_version(
    source_id: uuid.UUID,
    request: Request,
    tasks: BackgroundTasks,
    ctx: Manager,
    db: DbDep,
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    settings = request.app.state.settings
    data = await file.read(settings.knowledge_max_bytes + 1)
    out, job_id = service.new_version(
        db,
        request.app.state.object_store,
        ctx.tenant_id,
        source_id,
        file.filename or "",
        data,
        settings.knowledge_max_bytes,
    )
    schedule(request, tasks, job_id)
    return ok(out.model_dump(mode="json"))


@router.post("/sources/{source_id}/reprocess", status_code=202)
def reprocess(
    source_id: uuid.UUID, request: Request, tasks: BackgroundTasks, ctx: Manager, db: DbDep
) -> dict[str, Any]:
    out, job_id = service.reprocess(db, ctx.tenant_id, source_id)
    schedule(request, tasks, job_id)
    return ok(out.model_dump(mode="json"))


@router.delete("/sources/{source_id}")
def delete_source(
    source_id: uuid.UUID, request: Request, tasks: BackgroundTasks, ctx: Manager, db: DbDep
) -> dict[str, Any]:
    out, keys = service.delete_source(db, ctx.tenant_id, source_id)
    store = request.app.state.object_store
    for key in keys:  # after the response: the tombstone has committed first
        tasks.add_task(store.delete, key)
    return ok(out.model_dump(mode="json"))
