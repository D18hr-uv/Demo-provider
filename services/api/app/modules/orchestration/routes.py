import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Depends, Request

from app.core.envelope import ok
from app.modules.identity.dependencies import DbDep
from app.modules.orchestration import approvals, controls, service
from app.modules.orchestration.schemas import (
    ApproveIn,
    EmergencyStopIn,
    RejectIn,
    ReviseIn,
    RunStart,
)
from app.modules.tenants.dependencies import TenantContext, require_permission

router = APIRouter(tags=["orchestration"])
Reader = Annotated[TenantContext, Depends(require_permission("agent.read"))]
Runner = Annotated[TenantContext, Depends(require_permission("agent.run"))]
ApprovalReader = Annotated[TenantContext, Depends(require_permission("approval.read"))]
Approver = Annotated[TenantContext, Depends(require_permission("approval.decide"))]
Controller = Annotated[TenantContext, Depends(require_permission("agent.control"))]
GovReader = Annotated[TenantContext, Depends(require_permission("governance.read"))]
Stopper = Annotated[TenantContext, Depends(require_permission("governance.emergency_stop"))]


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


@router.get("/approvals")
def list_approvals(ctx: ApprovalReader, db: DbDep, status: str = "pending") -> dict[str, Any]:
    return ok(approvals.list_approvals(db, ctx.tenant_id, None if status == "all" else status))


@router.get("/approvals/{approval_id}")
def get_approval(approval_id: uuid.UUID, ctx: ApprovalReader, db: DbDep) -> dict[str, Any]:
    return ok(approvals.approval_out(db, approvals.require(db, ctx.tenant_id, approval_id)))


@router.post("/approvals/{approval_id}/approve")
def approve(
    approval_id: uuid.UUID,
    body: ApproveIn,
    request: Request,
    background: BackgroundTasks,
    ctx: Approver,
    db: DbDep,
) -> dict[str, Any]:
    out = approvals.approve(db, ctx, approval_id, body.payload_hash, body.reason)
    kick_worker(request, background)
    return ok(out)


@router.post("/approvals/{approval_id}/reject")
def reject(
    approval_id: uuid.UUID,
    body: RejectIn,
    request: Request,
    background: BackgroundTasks,
    ctx: Approver,
    db: DbDep,
) -> dict[str, Any]:
    out = approvals.reject(db, ctx, approval_id, body.reason)
    kick_worker(request, background)
    return ok(out)


@router.post("/approvals/{approval_id}/revise", status_code=201)
def revise(approval_id: uuid.UUID, body: ReviseIn, ctx: Approver, db: DbDep) -> dict[str, Any]:
    return ok(approvals.revise(db, ctx, approval_id, body.changes))


@router.post("/agent-runs/{run_id}/pause")
def pause(run_id: uuid.UUID, ctx: Controller, db: DbDep) -> dict[str, Any]:
    run = controls.pause_run(db, ctx.tenant_id, run_id)
    return ok(service.run_out(db, run).model_dump(mode="json"))


@router.post("/agent-runs/{run_id}/resume")
def resume(
    run_id: uuid.UUID, request: Request, background: BackgroundTasks, ctx: Controller, db: DbDep
) -> dict[str, Any]:
    run = controls.resume_run(db, ctx.tenant_id, run_id)
    out = service.run_out(db, run)
    kick_worker(request, background)
    return ok(out.model_dump(mode="json"))


@router.post("/agent-runs/{run_id}/cancel")
def cancel(run_id: uuid.UUID, ctx: Controller, db: DbDep) -> dict[str, Any]:
    run = controls.cancel_run(db, ctx.tenant_id, run_id)
    return ok(service.run_out(db, run).model_dump(mode="json"))


@router.get("/governance/emergency-stop")
def get_stop(ctx: GovReader, db: DbDep) -> dict[str, Any]:
    return ok(controls.stop_state(db, ctx.tenant_id))


@router.post("/governance/emergency-stop")
def set_stop(body: EmergencyStopIn, ctx: Stopper, db: DbDep) -> dict[str, Any]:
    return ok(controls.set_stop(db, ctx.tenant_id, ctx.user_id, body.active, body.reason))
