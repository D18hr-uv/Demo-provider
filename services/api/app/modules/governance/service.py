"""Gather policy inputs from the database, evaluate, and record the decision."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.agents import grants
from app.modules.agents.service import require_agent
from app.modules.governance.models import PolicyDecision
from app.modules.governance.policy import PolicyInputs, evaluate
from app.modules.governance.schemas import DecisionOut, EvaluateIn, EvaluateOut
from app.modules.orchestration.controls import is_stopped
from app.modules.tools.manifest import get_tool

CONTACT_TOOLS = {"email.send": "email"}


def _recipient_suppressed(
    db: Session, tenant_id: uuid.UUID, tool_name: str, recipient: str | None
) -> bool:
    channel = CONTACT_TOOLS.get(tool_name)
    if channel is None or not recipient:
        return False
    from app.modules.conversations import suppression

    return suppression.is_suppressed(db, tenant_id, channel, [suppression.match_key(recipient)])


def evaluate_action(
    db: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
    data: EvaluateIn,
    run_id: uuid.UUID | None = None,
    recipient: str | None = None,
) -> EvaluateOut:
    agent = require_agent(db, tenant_id, data.agent_id)  # 404 before anything is recorded
    tool = get_tool(data.tool_name)
    grant = next((g for g in grants.grant_rows(db, agent) if g.tool_name == data.tool_name), None)
    inputs = PolicyInputs(
        agent_status=agent.status,
        autonomy_preset=agent.autonomy_preset,
        tool_name=data.tool_name,
        tool=tool,
        grant_scopes=list(grant.scopes) if grant else None,
        requested_scopes=list(data.scopes),
        emergency_stop=is_stopped(db, tenant_id),
        suppressed=_recipient_suppressed(db, tenant_id, data.tool_name, recipient),
    )
    decision = evaluate(inputs)
    row = PolicyDecision(
        tenant_id=tenant_id,
        agent_id=agent.id,
        agent_version=agent.current_version,
        tool_name=data.tool_name,
        risk_class=tool.risk_class if tool else None,
        requested_scopes=list(data.scopes),
        outcome=decision.outcome,
        reason_codes=decision.reason_codes,
        policy_version=decision.policy_version,
        inputs_hash=inputs.inputs_hash(),
        actor_user_id=user_id,
        run_id=run_id,
    )
    db.add(row)
    db.flush()
    return EvaluateOut(
        decision_id=row.id,
        outcome=row.outcome,
        reason_codes=list(row.reason_codes),
        policy_version=row.policy_version,
        inputs_hash=row.inputs_hash,
        agent_version=row.agent_version,
    )


def list_decisions(
    db: Session, tenant_id: uuid.UUID, agent_id: uuid.UUID | None, limit: int = 100
) -> list[DecisionOut]:
    query = select(PolicyDecision).where(PolicyDecision.tenant_id == tenant_id)
    if agent_id is not None:
        query = query.where(PolicyDecision.agent_id == agent_id)
    query = query.order_by(PolicyDecision.created_at.desc(), PolicyDecision.id).limit(limit)
    return [DecisionOut.model_validate(d) for d in db.scalars(query)]
