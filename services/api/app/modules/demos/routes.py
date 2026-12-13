import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, File, Request, Response, UploadFile

from app.core.envelope import ok
from app.modules.demos import preview, service
from app.modules.demos.schemas import DemoIn, DemoPatch, PreviewIn, StepsIn
from app.modules.identity.dependencies import DbDep
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["demos"])
Reader = Annotated[TenantContext, Depends(require_permission("demo.read"))]
Manager = Annotated[TenantContext, Depends(require_permission("demo.manage"))]


@router.post("/demos", status_code=201)
def create_demo(body: DemoIn, ctx: Manager, db: DbDep) -> dict[str, Any]:
    return ok(service.demo_out(db, service.create_demo(db, ctx.tenant_id, body)))


@router.get("/demos")
def list_demos(ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok([service.summary_out(db, d) for d in service.list_demos(db, ctx.tenant_id)])


@router.get("/demos/{demo_id}")
def get_demo(demo_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.demo_out(db, service.get_demo(db, ctx.tenant_id, demo_id)))


@router.patch("/demos/{demo_id}")
def patch_demo(demo_id: uuid.UUID, body: DemoPatch, ctx: Manager, db: DbDep) -> dict[str, Any]:
    return ok(service.demo_out(db, service.update_demo(db, ctx.tenant_id, demo_id, body)))


@router.put("/demos/{demo_id}/steps")
def put_steps(demo_id: uuid.UUID, body: StepsIn, ctx: Manager, db: DbDep) -> dict[str, Any]:
    demo = service.replace_steps(db, ctx.tenant_id, demo_id, body.steps, body.revision)
    return ok(service.demo_out(db, demo))


@router.post("/demos/{demo_id}/clone", status_code=201)
def clone_demo(demo_id: uuid.UUID, ctx: Manager, db: DbDep) -> dict[str, Any]:
    return ok(service.demo_out(db, service.clone_demo(db, ctx.tenant_id, demo_id)))


@router.post("/demos/{demo_id}/assets", status_code=201)
async def upload_asset(
    demo_id: uuid.UUID,
    request: Request,
    ctx: Manager,
    db: DbDep,
    file: Annotated[UploadFile, File()],
) -> dict[str, Any]:
    data = await file.read(service.MAX_ASSET_BYTES + 1)
    asset = service.add_asset(
        db, request.app.state.object_store, ctx.tenant_id, demo_id, file.filename or "", data
    )
    return ok(service.asset_out(asset))


@router.get("/demos/{demo_id}/assets")
def list_assets(demo_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    demo = service.get_demo(db, ctx.tenant_id, demo_id)
    return ok([service.asset_out(a) for a in service.assets_of(db, demo)])


@router.get("/demos/{demo_id}/assets/{asset_id}/content")
def asset_content(
    demo_id: uuid.UUID, asset_id: uuid.UUID, request: Request, ctx: Reader, db: DbDep
) -> Response:
    asset = service.get_asset(db, ctx.tenant_id, demo_id, asset_id)
    data = request.app.state.object_store.get(asset.object_key)
    return Response(
        content=data,
        media_type=asset.media_type,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


@router.delete("/demos/{demo_id}/assets/{asset_id}", status_code=204)
def delete_asset(demo_id: uuid.UUID, asset_id: uuid.UUID, ctx: Manager, db: DbDep) -> Response:
    service.delete_asset(db, ctx.tenant_id, demo_id, asset_id)
    return Response(status_code=204)


@router.post("/demos/{demo_id}/preview")
def preview_demo(demo_id: uuid.UUID, body: PreviewIn, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(preview.preview(db, ctx.tenant_id, demo_id, body.question))


@router.post("/demos/{demo_id}/publish")
def publish_demo(demo_id: uuid.UUID, ctx: Manager, db: DbDep) -> dict[str, Any]:
    return ok(service.demo_out(db, preview.publish(db, ctx.tenant_id, demo_id, ctx.user_id)))


@router.get("/demos/{demo_id}/versions")
def list_versions(demo_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(preview.versions(db, ctx.tenant_id, demo_id))
