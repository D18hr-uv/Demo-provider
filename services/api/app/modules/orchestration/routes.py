import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.orchestration import service
from app.modules.orchestration.schemas import RunStart
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["orchestration"])
Reader = Annotated[TenantContext, Depends(require_permission("agent.read"))]
Runner = Annotated[TenantContext, Depends(require_permission("agent.run"))]


def kick_worker(request: Request, background: BackgroundTasks) -> None:
    """Process queued work right after the response (the request transaction has committed).

    The standalone worker (``make worker``) remains the durable path: it also recovers work
    whose worker died mid-run.
    """
    worker = getattr(request.app.state, "run_worker", None)
    if worker is not None:
        background.add_task(worker)


@router.post("/agents/{agent_id}/runs", status_code=202)
def start_run(
    agent_id: uuid.UUID,
    body: RunStart,
    request: Request,
    background: BackgroundTasks,
    ctx: Runner,
    db: DbDep,
) -> dict[str, Any]:
    run = service.start_run(db, ctx, agent_id, body.lead_id)
    out = service.run_out(db, run)
    kick_worker(request, background)
    return ok(out.model_dump(mode="json"))


@router.get("/agents/{agent_id}/runs")
def list_agent_runs(agent_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    runs = service.list_runs(db, ctx.tenant_id, agent_id=agent_id)
    return ok([r.model_dump(mode="json") for r in runs])


@router.get("/agent-runs")
def list_runs(ctx: Reader, db: DbDep, lead_id: uuid.UUID | None = None) -> dict[str, Any]:
    runs = service.list_runs(db, ctx.tenant_id, lead_id=lead_id)
    return ok([r.model_dump(mode="json") for r in runs])


@router.get("/agent-runs/{run_id}")
def get_run(run_id: uuid.UUID, ctx: Reader, db: DbDep) -> dict[str, Any]:
    return ok(service.get_run(db, ctx.tenant_id, run_id).model_dump(mode="json"))
