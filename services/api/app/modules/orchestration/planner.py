"""Deterministic agent planner (Stage A has no model): role + lead → a fixed list of tool calls.

Pure: no I/O. The runner resolves the ``{evidence}`` placeholder from the run's own search result.
"""

from datetime import datetime, time, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict

EVIDENCE = "{evidence}"


class LeadView(BaseModel):
    model_config = ConfigDict(frozen=True)

    lead_id: str
    full_name: str
    email: str | None
    title: str | None
    company_name: str | None
    industry: str | None
    notes: str | None


class PlannedCall(BaseModel):
    model_config = ConfigDict(frozen=True)

    tool_name: str
    input: dict[str, Any]
    purpose: str


def _query(lead: LeadView) -> str:
    if lead.notes and lead.notes.strip():
        return lead.notes.strip()[:300]
    parts = [p for p in (lead.company_name, lead.industry) if p]
    return " ".join(parts)[:300] or lead.full_name


def _next_weekday_10(now: datetime) -> datetime:
    day = now.date() + timedelta(days=1)
    while day.weekday() >= 5:
        day += timedelta(days=1)
    return datetime.combine(day, time(10, 0), tzinfo=now.tzinfo)


def _email(lead: LeadView, business_name: str, agent_name: str, disclosure: str) -> dict[str, Any]:
    first = lead.full_name.split()[0] if lead.full_name.split() else lead.full_name
    company = lead.company_name or "your team"
    body = (
        f"Hi {first},\n\n"
        f"I'm {agent_name} from {business_name}. {EVIDENCE}\n\n"
        f"Would a 20-minute demo next week be useful for {company}?\n\n"
        f"{disclosure}"
    )
    return {
        "lead_id": lead.lead_id,
        "to": lead.email,
        "subject": f"{business_name} for {company}",
        "body": body,
    }


def plan(
    role: str,
    lead: LeadView,
    *,
    business_name: str,
    agent_name: str,
    disclosure: str,
    now: datetime,
) -> list[PlannedCall]:
    read = PlannedCall(
        tool_name="lead.read", input={"lead_id": lead.lead_id}, purpose="Read the lead record."
    )
    search = PlannedCall(
        tool_name="knowledge.search",
        input={"query": _query(lead)},
        purpose="Find approved knowledge relevant to the lead.",
    )
    if role in ("outreach", "sales"):
        calls = [read, search]
        if lead.email:
            calls.append(
                PlannedCall(
                    tool_name="email.send",
                    input=_email(lead, business_name, agent_name, disclosure),
                    purpose="Send a first-touch email.",
                )
            )
        return calls
    if role == "follow_up":
        note = f"Follow-up planned by {agent_name}: check in with {lead.full_name}."
        return [
            read,
            PlannedCall(
                tool_name="crm.note.create",
                input={"lead_id": lead.lead_id, "body": note},
                purpose="Log a follow-up note.",
            ),
        ]
    if role == "demo":
        meeting = {
            "lead_id": lead.lead_id,
            "starts_at": _next_weekday_10(now).isoformat(),
            "duration_min": 30,
        }
        return [
            read,
            search,
            PlannedCall(tool_name="meeting.book", input=meeting, purpose="Book a product demo."),
        ]
    return [read, search]
