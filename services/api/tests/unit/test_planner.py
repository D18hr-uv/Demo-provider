"""P6 deterministic planner: a pure function of the agent role and the lead."""

from datetime import UTC, datetime

from app.modules.orchestration.planner import LeadView, plan

LEAD = LeadView(
    lead_id="7b6f3c1e-0000-4000-8000-000000000001",
    full_name="Aarav Mehta",
    email="aarav@kestrel-logistics.example",
    title="Head of Operations",
    company_name="Kestrel Logistics",
    industry="Logistics",
    notes="Asked about approval workflows",
)
NOW = datetime(2026, 12, 4, 15, 0, tzinfo=UTC)  # a Friday
KW = {"business_name": "Northstar Flow", "agent_name": "Owen", "disclosure": "I am an AI agent."}


def _tools(role: str, lead: LeadView = LEAD) -> list[str]:
    return [c.tool_name for c in plan(role, lead, now=NOW, **KW)]


def test_research_plan_is_read_only() -> None:
    calls = plan("research", LEAD, now=NOW, **KW)
    assert [c.tool_name for c in calls] == ["lead.read", "knowledge.search"]
    assert calls[0].input == {"lead_id": LEAD.lead_id}
    assert calls[1].input == {"query": "Asked about approval workflows"}


def test_search_query_falls_back_to_company_and_industry() -> None:
    lead = LEAD.model_copy(update={"notes": None})
    assert plan("research", lead, now=NOW, **KW)[1].input == {
        "query": "Kestrel Logistics Logistics"
    }


def test_outreach_plan_ends_with_an_email_to_the_lead() -> None:
    calls = plan("outreach", LEAD, now=NOW, **KW)
    assert [c.tool_name for c in calls] == ["lead.read", "knowledge.search", "email.send"]
    email = calls[2].input
    assert email["to"] == LEAD.email and email["lead_id"] == LEAD.lead_id
    assert email["subject"] == "Northstar Flow for Kestrel Logistics"
    assert email["body"].startswith("Hi Aarav,")
    assert "{evidence}" in email["body"]  # filled from the search result at run time
    assert email["body"].rstrip().endswith("I am an AI agent.")


def test_outreach_without_email_omits_the_send() -> None:
    lead = LEAD.model_copy(update={"email": None})
    assert _tools("outreach", lead) == ["lead.read", "knowledge.search"]


def test_follow_up_and_demo_plans() -> None:
    assert _tools("follow_up") == ["lead.read", "crm.note.create"]
    demo = plan("demo", LEAD, now=NOW, **KW)
    assert [c.tool_name for c in demo] == ["lead.read", "knowledge.search", "meeting.book"]
    assert demo[2].input["starts_at"] == "2026-12-07T10:00:00+00:00"  # next weekday 10:00 UTC
    assert demo[2].input["duration_min"] == 30


def test_unknown_role_gets_the_research_plan() -> None:
    assert _tools("generalist") == ["lead.read", "knowledge.search"]
    assert _tools("something_new") == ["lead.read", "knowledge.search"]


def test_same_inputs_same_plan() -> None:
    assert plan("outreach", LEAD, now=NOW, **KW) == plan("outreach", LEAD, now=NOW, **KW)
