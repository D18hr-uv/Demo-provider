"""Deterministic agent runner (P6-03): advance a run one tool call at a time.

Each tool call is its own transaction under the run's row lock:
plan (first pass) → validate input against the tool schema → policy decision (recorded) →
ALLOW: execute once (idempotency key ``run:position``) and record the result /
REQUIRE_APPROVAL: wait for a human / DENY: block and fail the run.
"""

import re
import uuid
from datetime import datetime
from typing import Any

from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.agents.models import Agent
from app.modules.businesses.models import BusinessProfile
from app.modules.crm import service as crm
from app.modules.governance.schemas import EvaluateIn
from app.modules.governance.service import evaluate_action
from app.modules.orchestration import executors, planner
from app.modules.orchestration.models import TERMINAL, AgentRun, ToolExecution
from app.modules.orchestration.service import add_step
from app.modules.orchestration.tasks import utcnow
from app.modules.tools.manifest import get_tool

MAX_PASSES = 50
FALLBACK_EVIDENCE = "We help operations teams run approvals and follow-ups without the busywork."


class _Stop(Exception):
    """Ends this pass; the run's status says why."""


def _lead_view(db: Session, run: AgentRun) -> planner.LeadView:
    assert run.lead_id is not None
    lead = crm.require_lead(db, run.tenant_id, run.lead_id)
    return planner.LeadView(
        lead_id=str(lead.id),
        full_name=lead.contact.full_name,
        email=lead.contact.email_norm,
        title=lead.contact.title,
        company_name=lead.company.name if lead.company else None,
        industry=lead.company.industry if lead.company else None,
        notes=lead.contact.notes,
    )


def _make_plan(db: Session, run: AgentRun, agent: Agent, now: datetime) -> list[dict[str, Any]]:
    business = (
        db.scalar(
            select(BusinessProfile.display_name).where(BusinessProfile.id == agent.business_id)
        )
        if agent.business_id
        else None
    )
    calls = planner.plan(
        agent.role,
        _lead_view(db, run),
        business_name=business or "our team",
        agent_name=agent.name,
        disclosure=agent.disclosure,
        now=run.created_at or now,
    )
    return [c.model_dump(mode="json") for c in calls]


def _evidence_line(db: Session, run: AgentRun) -> str:
    output = db.scalar(
        select(ToolExecution.output_json)
        .where(
            ToolExecution.run_id == run.id,
            ToolExecution.tool_name == "knowledge.search",
            ToolExecution.status == "succeeded",
        )
        .order_by(ToolExecution.seq.desc())
    )
    for item in (output or {}).get("evidence", []):
        text = " ".join(str(item.get("text", "")).split())
        sentence = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0].strip()
        if sentence:
            return sentence[:200]
    return FALLBACK_EVIDENCE


def _resolve(db: Session, run: AgentRun, data: dict[str, Any]) -> dict[str, Any]:
    if not any(isinstance(v, str) and planner.EVIDENCE in v for v in data.values()):
        return data
    line = _evidence_line(db, run)
    return {
        k: v.replace(planner.EVIDENCE, line) if isinstance(v, str) else v for k, v in data.items()
    }


def _finish(
    db: Session, run: AgentRun, status: str, now: datetime, error: str | None = None
) -> None:
    run.status, run.ended_at, run.error_code = status, now, error
    summary = "Run completed." if status == "completed" else f"Run failed: {error}."
    add_step(db, run, status, summary, data={"error_code": error} if error else None)
    raise _Stop


def _gate_approval(
    db: Session, run: AgentRun, call: dict[str, Any], data: dict[str, Any], decision: Any
) -> dict[str, Any] | None:
    """REQUIRE_APPROVAL: wait for a human (approvals are bound to the payload in Task 5)."""
    run.status = "waiting_approval"
    add_step(db, run, "approval_requested", "Waiting for approval.", tool_name=call["tool_name"])
    raise _Stop


def _on_deny(
    db: Session, run: AgentRun, call: dict[str, Any], decision: Any, now: datetime
) -> None:
    add_step(
        db,
        run,
        "blocked",
        f"Blocked by policy: {call['tool_name']} ({', '.join(decision.reason_codes)}).",
        tool_name=call["tool_name"],
        data={"reason_codes": decision.reason_codes},
        decision_id=decision.decision_id,
    )
    _finish(db, run, "failed", now, "POLICY_DENIED")


def _step(db: Session, run_id: uuid.UUID, now: datetime) -> None:
    run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
    if run is None or run.status in TERMINAL:
        raise _Stop
    if run.status == "queued":
        run.status, run.started_at = "running", run.started_at or now
        add_step(db, run, "started", "Run started.")
    if run.status != "running":
        raise _Stop
    agent = db.scalar(select(Agent).where(Agent.id == run.agent_id))
    assert agent is not None
    if run.plan_json is None:
        run.plan_json = _make_plan(db, run, agent, now)
        tools = [c["tool_name"] for c in run.plan_json]
        add_step(
            db,
            run,
            "plan",
            f"Planned {len(tools)} step(s): {', '.join(tools)}.",
            data={"plan": tools},
        )
    if run.cursor >= len(run.plan_json):
        _finish(db, run, "completed", now)
    if run.steps_used >= run.step_budget:
        _finish(db, run, "failed", now, "STEP_BUDGET_EXCEEDED")

    call = run.plan_json[run.cursor]
    spec = get_tool(call["tool_name"])
    data = _resolve(db, run, call["input"])
    if spec is not None:
        try:
            data = spec.input_model.model_validate(data).model_dump(mode="json")
        except ValidationError as exc:
            errors = [
                {"field": ".".join(map(str, e["loc"])), "message": e["msg"]} for e in exc.errors()
            ]
            add_step(
                db,
                run,
                "failed",
                f"Invalid input for {call['tool_name']}.",
                tool_name=call["tool_name"],
                data={"errors": errors},
            )
            run.status, run.ended_at, run.error_code = "failed", now, "INVALID_TOOL_INPUT"
            raise _Stop from exc

    decision = evaluate_action(
        db,
        run.tenant_id,
        None,
        EvaluateIn(agent_id=agent.id, tool_name=call["tool_name"]),
        run_id=run.id,
    )
    add_step(
        db,
        run,
        "policy",
        f"Policy {decision.outcome} for {call['tool_name']}.",
        tool_name=call["tool_name"],
        data={
            "outcome": decision.outcome,
            "reason_codes": decision.reason_codes,
            "policy_version": decision.policy_version,
        },
        decision_id=decision.decision_id,
    )
    if decision.outcome == "DENY":
        _on_deny(db, run, call, decision, now)
    if decision.outcome == "REQUIRE_APPROVAL":
        approved = _gate_approval(db, run, call, data, decision)
        if approved is None:
            run.cursor += 1  # skipped (rejected / expired)
            return
        data = approved
    _execute(db, run, call["tool_name"], data, now)


def _execute(
    db: Session, run: AgentRun, tool_name: str, data: dict[str, Any], now: datetime
) -> None:
    key = f"{run.id}:{run.cursor}"
    execution = db.scalar(
        select(ToolExecution).where(
            ToolExecution.tenant_id == run.tenant_id, ToolExecution.idempotency_key == key
        )
    )
    if execution is None:
        execution = ToolExecution(
            tenant_id=run.tenant_id,
            run_id=run.id,
            seq=run.cursor,
            tool_name=tool_name,
            idempotency_key=key,
            input_json=data,
            status="started",
            provider_mode=executors.provider_mode(tool_name),
        )
        db.add(execution)
        db.flush()
    if execution.status != "succeeded":
        outcome = executors.execute(db, run, execution)
        execution.output_json, execution.status, execution.finished_at = (
            outcome.output,
            "succeeded",
            now,
        )
        summary = outcome.summary
    else:
        summary = "Already done earlier; not repeated."
    add_step(
        db,
        run,
        "tool_result",
        summary,
        tool_name=tool_name,
        data={"output": execution.output_json, "provider_mode": execution.provider_mode},
    )
    run.cursor += 1
    run.steps_used += 1


def advance(engine: Engine, run_id: uuid.UUID, now: datetime | None = None) -> str:
    """Advance until the run finishes or must wait. Returns the run's status afterwards."""
    for _ in range(MAX_PASSES):
        with Session(engine) as db, db.begin():
            try:
                _step(db, run_id, now or utcnow())
                continue
            except _Stop:
                pass
        break
    with Session(engine) as db:
        status = db.scalar(select(AgentRun.status).where(AgentRun.id == run_id))
    return status or "missing"
