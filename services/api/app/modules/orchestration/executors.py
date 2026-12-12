"""Execution adapters for the tool manifest. Only these run; model output never picks code.

Read-only tools read, ``crm.note.create`` writes a lead activity, ``email.send`` queues a LOCAL
email through the governed send pipeline (P7: the dispatcher delivers it to Mailpit outside this
transaction, after re-checking opt-out), and ``meeting.book`` is SIMULATED — it records what would
have been booked in ``simulated_outbox``.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.agents.models import Agent
from app.modules.crm import service as crm
from app.modules.knowledge import service as knowledge
from app.modules.orchestration.models import AgentRun, SimulatedMessage, ToolExecution


@dataclass(frozen=True)
class Outcome:
    output: dict[str, Any]
    summary: str


def provider_mode(tool_name: str) -> str:
    if tool_name == "email.send":
        return "LOCAL"
    return "SIMULATED" if tool_name == "meeting.book" else "LOCAL_REAL"


def _email(db: Session, run: AgentRun, data: dict[str, Any]) -> Outcome:
    from app.modules.conversations import service as conversations

    lead_id = uuid.UUID(str(data["lead_id"]))
    conv, _ = conversations.open_conversation(db, run.tenant_id, lead_id, "email")
    address = conversations.address_for("email", conversations.contact_of(db, conv))
    if (address or "").lower() != str(data["to"]).lower():
        # The approved recipient is no longer the lead's address: never send elsewhere.
        out = {"status": "blocked", "reason_codes": ["RECIPIENT_CHANGED"]}
        return Outcome(out, "Not sent: the lead's email address changed after approval.")
    try:
        message = conversations.request_send(
            db,
            run.tenant_id,
            conv,
            sender_type="agent",
            sender_id=run.agent_id,
            body=data["body"],
            subject=data["subject"],
            run_id=run.id,
        )
    except AppError as exc:
        if exc.code != "SEND_BLOCKED":
            raise
        codes = [str(d.get("code")) for d in exc.details]
        return Outcome({"status": "blocked", "reason_codes": codes}, f"Not sent: {exc.message}")
    out = {
        "message_id": str(message.id),
        "conversation_id": str(conv.id),
        "provider_mode": "LOCAL",
        "status": "queued",
    }
    return Outcome(out, f"Email to {data['to']} queued for the local Mailpit inbox (LOCAL).")


def _lead_read(db: Session, run: AgentRun, data: dict[str, Any]) -> Outcome:
    lead = crm.require_lead(db, run.tenant_id, uuid.UUID(str(data["lead_id"])))
    out = {
        "name": lead.contact.full_name,
        "title": lead.contact.title,
        "company": lead.company.name if lead.company else None,
        "industry": lead.company.industry if lead.company else None,
        "stage": lead.stage.code,
        "qualification": lead.qualification,
    }
    where = f" ({out['company']})" if out["company"] else ""
    return Outcome(out, f"Read lead {out['name']}{where}.")


def _knowledge_search(db: Session, run: AgentRun, data: dict[str, Any]) -> Outcome:
    agent = db.scalar(select(Agent).where(Agent.id == run.agent_id))
    result = knowledge.search_as_agent(db, run.tenant_id, agent, data["query"])
    evidence = [{"title": e.title, "text": e.text[:300]} for e in result.evidence[:3]]
    out = {"status": result.status, "reason": result.reason, "evidence": evidence}
    if result.status == "ANSWERED" and evidence:
        return Outcome(out, f"Found {len(evidence)} cited passage(s) in approved knowledge.")
    return Outcome(out, "No approved knowledge matched; the agent will not invent any.")


def _note(db: Session, run: AgentRun, data: dict[str, Any]) -> Outcome:
    lead_id = uuid.UUID(str(data["lead_id"]))
    crm.require_lead(db, run.tenant_id, lead_id)
    activity = crm.record_activity(
        db,
        run.tenant_id,
        "lead",
        lead_id,
        "agent.note",
        run.agent_id,
        data["body"],
        ref_id=run.id,
        details={"run_id": str(run.id)},
        actor_type="agent",
    )
    return Outcome({"activity_id": str(activity.id)}, "Added a note to the lead.")


def _simulated(
    db: Session, run: AgentRun, execution: ToolExecution, data: dict[str, Any]
) -> Outcome:
    lead_id = uuid.UUID(str(data["lead_id"]))
    lead = crm.require_lead(db, run.tenant_id, lead_id)
    channel, recipient = "meeting", lead.contact.email_norm or lead.contact.full_name
    subject = f"Demo with {lead.contact.full_name}"
    body = f"{data['starts_at']} for {data['duration_min']} minutes"
    summary = f"Meeting booked for {data['starts_at']} (SIMULATED)."
    activity, text = "meeting.simulated", f"Meeting (SIMULATED): {body}"
    message = SimulatedMessage(
        tenant_id=run.tenant_id,
        execution_id=execution.id,
        lead_id=lead_id,
        channel=channel,
        recipient=recipient,
        subject=subject,
        body=body,
    )
    db.add(message)
    db.flush()
    crm.record_activity(
        db,
        run.tenant_id,
        "lead",
        lead_id,
        activity,
        run.agent_id,
        text,
        ref_id=run.id,
        details={"run_id": str(run.id), "message_id": str(message.id)},
        actor_type="agent",
    )
    return Outcome(
        {"message_id": str(message.id), "provider_mode": "SIMULATED", "channel": channel},
        summary,
    )


def execute(db: Session, run: AgentRun, execution: ToolExecution) -> Outcome:
    data = execution.input_json
    name = execution.tool_name
    if name == "lead.read":
        return _lead_read(db, run, data)
    if name == "knowledge.search":
        return _knowledge_search(db, run, data)
    if name == "crm.note.create":
        return _note(db, run, data)
    if name == "email.send":
        return _email(db, run, data)
    if name == "meeting.book":
        return _simulated(db, run, execution, data)
    raise ValueError(f"No executor for {name}")
