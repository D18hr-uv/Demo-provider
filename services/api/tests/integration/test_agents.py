"""P2-03, FR-AGENT-001/002/004: agent profiles with immutable versions."""

from sqlalchemy import Engine

from tests.conftest import add_member, create_tenant, register

AGENT = {"name": "Owen", "role": "outreach", "objective": "Draft first-touch emails"}


def _tenant(api, email: str = "o@x.test"):  # type: ignore[no-untyped-def]
    c = api()
    register(c, email)
    t = create_tenant(c, f"T {email}")
    return c, {"X-Tenant-ID": t["id"]}, t


def _agent(c, h, **kw):  # type: ignore[no-untyped-def]
    r = c.post("/api/v1/agents", headers=h, json={**AGENT, **kw})
    assert r.status_code == 201, r.text
    return r.json()["data"]


def test_create_defaults(api) -> None:  # type: ignore[no-untyped-def]
    c, h, t = _tenant(api)
    a = _agent(c, h)
    assert (a["role"], a["autonomy_preset"], a["status"], a["current_version"]) == (
        "outreach",
        "assistant",
        "draft",
        1,
    )
    assert a["disclosure"] == f"I'm Owen, an AI assistant for {t['name']}."
    assert a["grants"] == []
    assert [x["id"] for x in c.get("/api/v1/agents", headers=h).json()["data"]] == [a["id"]]


def test_disclosure_names_business_when_linked(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _tenant(api)
    b = c.post(
        "/api/v1/businesses",
        headers=h,
        json={"display_name": "Northstar", "industry": "SaaS", "country": "IN", "timezone": "UTC"},
    ).json()["data"]
    a = _agent(c, h, business_id=b["id"])
    assert a["disclosure"] == "I'm Owen, an AI assistant for Northstar."


def test_update_creates_new_immutable_version(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _tenant(api)
    a = _agent(c, h)
    r = c.patch(f"/api/v1/agents/{a['id']}", headers=h, json={"tone": "warm", "status": "active"})
    assert r.status_code == 200
    assert r.json()["data"]["current_version"] == 2
    versions = c.get(f"/api/v1/agents/{a['id']}/versions", headers=h).json()["data"]
    assert [v["version"] for v in versions] == [2, 1]
    v2, v1 = versions
    assert v1["config"]["status"] == "draft" and v1["config"]["tone"] is None
    assert v2["config"]["status"] == "active" and v2["config"]["tone"] == "warm"
    assert v1["prompt_version"] == "v1"


def test_empty_patch_rejected(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _tenant(api)
    a = _agent(c, h)
    assert c.patch(f"/api/v1/agents/{a['id']}", headers=h, json={}).status_code == 422


def test_invalid_role_and_preset(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _tenant(api)
    r = c.post(
        "/api/v1/agents", headers=h, json={**AGENT, "role": "boss", "autonomy_preset": "yolo"}
    )
    assert r.status_code == 422
    assert {d["field"] for d in r.json()["error"]["details"]} == {"role", "autonomy_preset"}


def test_analyst_cannot_manage(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _tenant(api)
    a = _agent(c, h)
    viewer = api()
    v = register(viewer, "v@x.test")
    add_member(clean_db, h["X-Tenant-ID"], v["id"], "analyst")
    assert viewer.get(f"/api/v1/agents/{a['id']}", headers=h).status_code == 200
    assert viewer.post("/api/v1/agents", headers=h, json=AGENT).status_code == 403
    assert (
        viewer.patch(f"/api/v1/agents/{a['id']}", headers=h, json={"tone": "x"}).status_code == 403
    )


def test_cross_tenant_agent_and_business(api) -> None:  # type: ignore[no-untyped-def]
    a_client, ha, _ = _tenant(api, "a@x.test")
    agent = _agent(a_client, ha)
    biz = a_client.post(
        "/api/v1/businesses",
        headers=ha,
        json={"display_name": "A", "industry": "SaaS", "country": "IN", "timezone": "UTC"},
    ).json()["data"]
    b_client, hb, _ = _tenant(api, "b@x.test")
    assert b_client.get(f"/api/v1/agents/{agent['id']}", headers=hb).status_code == 404
    assert b_client.get(f"/api/v1/agents/{agent['id']}/versions", headers=hb).status_code == 404
    r = b_client.post("/api/v1/agents", headers=hb, json={**AGENT, "business_id": biz["id"]})
    assert r.status_code == 404
