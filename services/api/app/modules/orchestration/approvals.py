"""P6-05 approval requests (FR-GOV-004/008).

An approval covers one exact payload: tool, tool version, agent and agent version, run, position
and input. Its sha256 is shown to the approver and must be echoed back to approve, so a payload
changed after the approver looked cannot be approved by mistake. Approvals expire; the runner
re-checks expiry, payload integrity, agent version and current policy before the action runs.
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.agents.models import Agent
from app.modules.crm import service as crm
from app.modules.orchestration import tasks
from app.modules.orchestration.models import TERMINAL, AgentRun, ApprovalRequest
from app.modules.tenants.dependencies import TenantContext
from app.modules.tools.manifest import get_tool

APPROVAL_TTL = timedelta(hours=24)
MIN_REASON = 5
RUN_TASK = "agent_run.advance"
# What an approver may edit before approving ("Edit and resubmit"); recipients are never editable.
REVISABLE = {
    "email.send": ("subject", "body"),
    "meeting.book": ("starts_at", "duration_min"),
    "crm.note.create": ("body",),
}


def now() -> datetime:
    return datetime.now(UTC)


def payload_hash(payload: dict[str, Any]) -> str:
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def build_payload(
    run: AgentRun, agent: Agent, tool_name: str, data: dict[str, Any]
) -> dict[str, Any]:
    spec = get_tool(tool_name)
    return {
        "tool_name": tool_name,
        "tool_version": spec.version if spec else None,
        "agent_id": str(agent.id),
        "agent_version": agent.current_version,
        "run_id": str(run.id),
        "seq": run.cursor,
        "input": data,
    }


def create(
    db: Session,
    run: AgentRun,
    tool_name: str,
    payload: dict[str, Any],
    policy: dict[str, Any],
    decision_id: uuid.UUID | None,
    supersedes: uuid.UUID | None = None,
) -> ApprovalRequest:
    at = now()
    row = ApprovalRequest(
        tenant_id=run.tenant_id,
        run_id=run.id,
        seq=payload["seq"],
        decision_id=decision_id,
        tool_name=tool_name,
        payload_json=payload,
        payload_hash=payload_hash(payload),
        policy_json=policy,
        status="pending",
        requested_at=at,
        expires_at=at + APPROVAL_TTL,
        supersedes_id=supersedes,
    )
    db.add(row)
    db.flush()
    return row


def current_for(db: Session, run: AgentRun) -> ApprovalRequest | None:
    """The live approval for the run's current position (superseded ones are history)."""
    return db.scalar(
        select(ApprovalRequest)
        .where(
            ApprovalRequest.run_id == run.id,
            ApprovalRequest.seq == run.cursor,
            ApprovalRequest.status != "superseded",
        )
        .order_by(ApprovalRequest.requested_at.desc(), ApprovalRequest.id.desc())
    )


def require(
    db: Session, tenant_id: uuid.UUID, approval_id: uuid.UUID, for_update: bool = False
) -> ApprovalRequest:
    stmt = select(ApprovalRequest).where(
        ApprovalRequest.id == approval_id, ApprovalRequest.tenant_id == tenant_id
    )
    if for_update:
        stmt = stmt.with_for_update()
    row = db.scalar(stmt)
    if row is None:
        raise not_found()
    return row


def approval_out(db: Session, a: ApprovalRequest) -> dict[str, Any]:
    from app.modules.orchestration.service import names_for

    run = db.get(AgentRun, a.run_id)
    agent_name, lead_name = names_for(db, run) if run else ("", None)
    spec = get_tool(a.tool_name)
    from app.modules.orchestration.executors import provider_mode

    return {
        "id": str(a.id),
        "run_id": str(a.run_id),
        "run_status": run.status if run else None,
        "agent_id": a.payload_json.get("agent_id"),
        "agent_name": agent_name,
        "agent_version": a.payload_json.get("agent_version"),
        "lead_id": str(run.lead_id) if run and run.lead_id else None,
        "lead_name": lead_name,
        "tool_name": a.tool_name,
        "tool_description": spec.description if spec else None,
        "risk_class": spec.risk_class if spec else None,
        "provider_mode": provider_mode(a.tool_name),
        "input": a.payload_json.get("input", {}),
        "revisable": list(REVISABLE.get(a.tool_name, ())),
        "payload_hash": a.payload_hash,
        "policy": a.policy_json,
        "decision_id": str(a.decision_id) if a.decision_id else None,
        "status": a.status,
        "requested_at": a.requested_at.isoformat(),
        "expires_at": a.expires_at.isoformat(),
        "decided_by": str(a.decided_by) if a.decided_by else None,
        "decided_at": a.decided_at.isoformat() if a.decided_at else None,
        "reason": a.reason,
        "supersedes_id": str(a.supersedes_id) if a.supersedes_id else None,
    }


def list_approvals(
    db: Session, tenant_id: uuid.UUID, status: str | None = "pending", limit: int = 100
) -> list[dict[str, Any]]:
    query = select(ApprovalRequest).where(ApprovalRequest.tenant_id == tenant_id)
    if status:
        query = query.where(ApprovalRequest.status == status)
    rows = db.scalars(
        query.order_by(ApprovalRequest.requested_at.desc(), ApprovalRequest.id).limit(limit)
    )
    return [approval_out(db, a) for a in rows]


def _lock_run(db: Session, a: ApprovalRequest) -> AgentRun:
    run = db.scalar(select(AgentRun).where(AgentRun.id == a.run_id).with_for_update())
    assert run is not None
    return run


def _requeue(db: Session, run: AgentRun) -> None:
    if run.status == "waiting_approval":
        run.status = "queued"
        tasks.enqueue(db, run.tenant_id, RUN_TASK, run.id)


def _expire_if_due(db: Session, a: ApprovalRequest, run: AgentRun) -> bool:
    if a.status == "pending" and a.expires_at <= now():
        a.status = "expired"
        _requeue(db, run)  # the run records the skip and moves on
        return True
    return False


def _record(db: Session, ctx: TenantContext, run: AgentRun, a: ApprovalRequest, verb: str) -> None:
    from app.modules.orchestration.service import add_step

    target = a.payload_json.get("input", {}).get("to") or a.tool_name
    summary = f"{verb.capitalize()} by a person: {a.tool_name} → {target}."
    add_step(
        db,
        run,
        "approval_decided",
        summary,
        tool_name=a.tool_name,
        data={"approval_id": str(a.id), "status": a.status, "reason": a.reason},
    )
    if run.lead_id is not None:
        crm.record_activity(
            db,
            run.tenant_id,
            "lead",
            run.lead_id,
            "agent.approval_decided",
            ctx.user_id,
            summary,
            ref_id=a.id,
            details={"run_id": str(run.id), "status": a.status, "reason": a.reason},
        )


def _pending_for_decision(
    db: Session, ctx: TenantContext, approval_id: uuid.UUID
) -> tuple[ApprovalRequest, AgentRun]:
    a = require(db, ctx.tenant_id, approval_id)
    run = _lock_run(db, a)  # run first, then approval: same order as the runner
    db.refresh(a, with_for_update=True)
    if _expire_if_due(db, a, run):
        db.commit()  # keep the expiry although we refuse
        raise AppError("APPROVAL_EXPIRED", "This approval has expired.", 409)
    if a.status != "pending":
        raise AppError("APPROVAL_NOT_PENDING", f"This approval is already {a.status}.", 409)
    if run.status in TERMINAL:
        raise AppError("RUN_NOT_ACTIVE", "This run has already finished.", 409)
    return a, run


def approve(
    db: Session, ctx: TenantContext, approval_id: uuid.UUID, seen_hash: str, reason: str | None
) -> dict[str, Any]:
    a, run = _pending_for_decision(db, ctx, approval_id)
    if seen_hash != a.payload_hash:
        raise AppError(
            "APPROVAL_PAYLOAD_CHANGED",
            "The action changed since you opened it. Review the current version.",
            409,
        )
    a.status, a.decided_by, a.decided_at = "approved", ctx.user_id, now()
    a.reason = " ".join((reason or "").split()) or None
    _record(db, ctx, run, a, "approved")
    _requeue(db, run)
    return approval_out(db, a)


def reject(db: Session, ctx: TenantContext, approval_id: uuid.UUID, reason: str) -> dict[str, Any]:
    reason = " ".join(reason.split())
    if len(reason) < MIN_REASON:
        raise AppError(
            "REASON_REQUIRED", f"Give a reason of at least {MIN_REASON} characters.", 422
        )
    a, run = _pending_for_decision(db, ctx, approval_id)
    a.status, a.decided_by, a.decided_at, a.reason = "rejected", ctx.user_id, now(), reason
    _record(db, ctx, run, a, "rejected")
    _requeue(db, run)
    return approval_out(db, a)


def revise(
    db: Session, ctx: TenantContext, approval_id: uuid.UUID, changes: dict[str, Any]
) -> dict[str, Any]:
    a, run = _pending_for_decision(db, ctx, approval_id)
    allowed = REVISABLE.get(a.tool_name, ())
    locked = sorted(k for k in changes if k not in allowed)
    if not changes or locked:
        raise AppError(
            "FIELD_LOCKED",
            "Only these fields can be edited: " + (", ".join(allowed) or "none") + ".",
            422,
            [{"code": "FIELD_LOCKED", "field": k, "message": "Not editable."} for k in locked],
        )
    spec = get_tool(a.tool_name)
    assert spec is not None
    data = {**a.payload_json["input"], **changes}
    try:
        data = spec.input_model.model_validate(data).model_dump(mode="json")
    except ValidationError as exc:
        raise AppError(
            "INVALID_TOOL_INPUT",
            "The edited action is not valid.",
            422,
            [
                {"code": "INVALID", "field": ".".join(map(str, e["loc"])), "message": e["msg"]}
                for e in exc.errors()
            ],
        ) from exc
    a.status, a.decided_by, a.decided_at = "superseded", ctx.user_id, now()
    db.flush()
    payload = {**a.payload_json, "input": data}
    new = create(db, run, a.tool_name, payload, a.policy_json, a.decision_id, supersedes=a.id)
    _record(db, ctx, run, a, "edited and resubmitted")
    return approval_out(db, new)


def cancel_pending(db: Session, run: AgentRun) -> None:
    for a in db.scalars(
        select(ApprovalRequest).where(
            ApprovalRequest.run_id == run.id, ApprovalRequest.status == "pending"
        )
    ):
        a.status, a.decided_at = "cancelled", now()
