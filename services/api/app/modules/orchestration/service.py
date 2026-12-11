"""P6-02 agent runs: start (run + task in one transaction), read, and the step timeline."""

import uuid
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError, not_found
from app.modules.agents.models import Agent
from app.modules.agents.service import require_agent
from app.modules.crm import service as crm
from app.modules.crm.models import Contact, Lead
from app.modules.orchestration import tasks
from app.modules.orchestration.models import AgentRun, AgentRunStep, ApprovalRequest
from app.modules.orchestration.schemas import RunOut, StepOut
from app.modules.tenants.dependencies import TenantContext

MODEL_VERSION = "deterministic-runner/1"
RUN_TASK = "agent_run.advance"
STEP_BUDGET = 8
GOALS = {
    "research": "Research the lead and gather cited evidence.",
    "qualification": "Check the lead's fit against approved knowledge.",
    "outreach": "Draft and send a first-touch email.",
    "sales": "Draft and send a first-touch email.",
    "follow_up": "Log a follow-up note on the lead.",
    "demo": "Book a product demo with the lead.",
    "generalist": "Research the lead and gather cited evidence.",
}


def require_run(
    db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID, for_update: bool = False
) -> AgentRun:
    stmt = select(AgentRun).where(AgentRun.id == run_id, AgentRun.tenant_id == tenant_id)
    if for_update:
        stmt = stmt.with_for_update()
    run = db.scalar(stmt)
    if run is None:
        raise not_found()
    return run


def start_run(db: Session, ctx: TenantContext, agent_id: uuid.UUID, lead_id: uuid.UUID) -> AgentRun:
    agent = require_agent(db, ctx.tenant_id, agent_id)
    lead = crm.require_lead(db, ctx.tenant_id, lead_id)
    if agent.status != "active":
        raise AppError("AGENT_NOT_ACTIVE", "Activate this agent before running it.", 409)
    from app.modules.orchestration.controls import require_not_stopped

    require_not_stopped(db, ctx.tenant_id)
    run = AgentRun(
        tenant_id=ctx.tenant_id,
        agent_id=agent.id,
        agent_version=agent.current_version,
        prompt_version=agent.prompt_version,
        model_version=MODEL_VERSION,
        lead_id=lead.id,
        goal=GOALS.get(agent.role, GOALS["generalist"]),
        status="queued",
        step_budget=STEP_BUDGET,
        created_by=ctx.user_id,
    )
    db.add(run)
    db.flush()
    tasks.enqueue(db, ctx.tenant_id, RUN_TASK, run.id)  # same transaction: the outbox
    return run


def add_step(
    db: Session,
    run: AgentRun,
    kind: str,
    summary: str,
    tool_name: str | None = None,
    data: dict[str, Any] | None = None,
    decision_id: uuid.UUID | None = None,
) -> AgentRunStep:
    """Callers hold the run row lock, so seq numbers cannot collide."""
    last = db.scalar(select(func.max(AgentRunStep.seq)).where(AgentRunStep.run_id == run.id))
    step = AgentRunStep(
        tenant_id=run.tenant_id,
        run_id=run.id,
        seq=(last or 0) + 1,
        kind=kind,
        tool_name=tool_name,
        summary=summary,
        data_json=data or {},
        decision_id=decision_id,
    )
    db.add(step)
    db.flush()
    return step


def pending_approval(db: Session, run: AgentRun) -> dict[str, Any] | None:
    from app.modules.orchestration import approvals

    row = db.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.run_id == run.id, ApprovalRequest.status == "pending")
        .order_by(ApprovalRequest.requested_at.desc())
    )
    return approvals.approval_out(db, row) if row else None


def names_for(db: Session, run: AgentRun) -> tuple[str, str | None]:
    agent_name = db.scalar(select(Agent.name).where(Agent.id == run.agent_id)) or ""
    lead_name = (
        db.scalar(
            select(Contact.full_name)
            .join(Lead, Lead.contact_id == Contact.id)
            .where(Lead.id == run.lead_id)
        )
        if run.lead_id
        else None
    )
    return agent_name, lead_name


def run_out(db: Session, run: AgentRun, with_steps: bool = True) -> RunOut:
    agent_name, lead_name = names_for(db, run)
    steps = (
        db.scalars(
            select(AgentRunStep)
            .where(AgentRunStep.tenant_id == run.tenant_id, AgentRunStep.run_id == run.id)
            .order_by(AgentRunStep.seq)
        ).all()
        if with_steps
        else []
    )
    return RunOut(
        id=run.id,
        agent_id=run.agent_id,
        agent_name=agent_name,
        agent_version=run.agent_version,
        prompt_version=run.prompt_version,
        model_version=run.model_version,
        lead_id=run.lead_id,
        lead_name=lead_name,
        goal=run.goal,
        status=run.status,
        cursor=run.cursor,
        step_budget=run.step_budget,
        steps_used=run.steps_used,
        error_code=run.error_code,
        pause_reason=run.pause_reason,
        created_at=run.created_at,
        started_at=run.started_at,
        ended_at=run.ended_at,
        steps=[
            StepOut(
                seq=s.seq,
                kind=s.kind,
                tool_name=s.tool_name,
                summary=s.summary,
                data=s.data_json,
                decision_id=s.decision_id,
                created_at=s.created_at,
            )
            for s in steps
        ],
        pending_approval=pending_approval(db, run),
    )


def get_run(db: Session, tenant_id: uuid.UUID, run_id: uuid.UUID) -> RunOut:
    return run_out(db, require_run(db, tenant_id, run_id))


def list_runs(
    db: Session,
    tenant_id: uuid.UUID,
    agent_id: uuid.UUID | None = None,
    lead_id: uuid.UUID | None = None,
    limit: int = 50,
) -> list[RunOut]:
    query = select(AgentRun).where(AgentRun.tenant_id == tenant_id)
    if agent_id is not None:
        require_agent(db, tenant_id, agent_id)
        query = query.where(AgentRun.agent_id == agent_id)
    if lead_id is not None:
        query = query.where(AgentRun.lead_id == lead_id)
    rows = db.scalars(query.order_by(AgentRun.created_at.desc(), AgentRun.id).limit(limit))
    return [run_out(db, r, with_steps=False) for r in rows]
