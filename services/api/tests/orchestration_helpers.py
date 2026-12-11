"""Shared setup for P6 orchestration tests: tenant, business, lead and an active agent."""

from typing import Any

from tests.conftest import create_tenant, register

BUSINESS = {
    "display_name": "Northstar Flow",
    "industry": "Software",
    "country": "IN",
    "timezone": "Asia/Kolkata",
}
LEAD = {
    "full_name": "Aarav Mehta",
    "email": "aarav@kestrel-logistics.example",
    "title": "Head of Operations",
    "company_name": "Kestrel Logistics",
    "company_domain": "kestrel-logistics.example",
    "country": "IN",
    "notes": "Asked about approval workflows",
}
GRANTS = {
    "research": ["lead.read", "knowledge.search"],
    "qualification": ["lead.read", "knowledge.search"],
    "outreach": ["lead.read", "knowledge.search", "email.send"],
    "follow_up": ["lead.read", "crm.note.create"],
    "demo": ["lead.read", "knowledge.search", "meeting.book"],
}


def setup(api, email: str = "o@x.test") -> dict[str, Any]:  # type: ignore[no-untyped-def]
    c = api()
    user = register(c, email)
    t = create_tenant(c)
    h = {"X-Tenant-ID": t["id"]}
    r = c.post("/api/v1/businesses", headers=h, json=BUSINESS)
    assert r.status_code == 201, r.text
    b = r.json()["data"]
    r = c.post("/api/v1/leads", headers=h, json={**LEAD, "business_id": b["id"]})
    assert r.status_code == 201, r.text
    return {"c": c, "h": h, "tenant": t, "business": b, "lead": r.json()["data"], "user": user}


def agent(  # type: ignore[no-untyped-def]
    s: dict[str, Any],
    role: str = "research",
    preset: str = "supervised",
    grants: list[str] | None = None,
    status: str = "active",
) -> dict[str, Any]:
    c, h = s["c"], s["h"]
    r = c.post(
        "/api/v1/agents",
        headers=h,
        json={
            "name": f"{role.title()} agent",
            "role": role,
            "objective": f"Do {role} work",
            "business_id": s["business"]["id"],
            "autonomy_preset": preset,
        },
    )
    assert r.status_code == 201, r.text
    a = r.json()["data"]
    tools = GRANTS.get(role, []) if grants is None else grants
    r = c.put(
        f"/api/v1/agents/{a['id']}/grants",
        headers=h,
        json={"grants": [{"tool_name": g} for g in tools]},
    )
    assert r.status_code == 200, r.text
    if status != "draft":
        r = c.patch(f"/api/v1/agents/{a['id']}", headers=h, json={"status": status})
        assert r.status_code == 200, r.text
    return c.get(f"/api/v1/agents/{a['id']}", headers=h).json()["data"]


def start(s: dict[str, Any], a: dict[str, Any], lead_id: str | None = None):  # type: ignore[no-untyped-def]
    return s["c"].post(
        f"/api/v1/agents/{a['id']}/runs",
        headers=s["h"],
        json={"lead_id": lead_id or s["lead"]["id"]},
    )


def run(s: dict[str, Any], run_id: str) -> dict[str, Any]:
    r = s["c"].get(f"/api/v1/agent-runs/{run_id}", headers=s["h"])
    assert r.status_code == 200, r.text
    return r.json()["data"]
