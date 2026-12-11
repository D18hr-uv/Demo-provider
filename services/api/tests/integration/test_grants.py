"""P2-04: least-privilege tool grants; only humans with agent.manage change them."""

from sqlalchemy import Engine

from tests.conftest import add_member, create_tenant, register


def _agent(api):  # type: ignore[no-untyped-def]
    c = api()
    register(c, "o@x.test")
    t = create_tenant(c)
    h = {"X-Tenant-ID": t["id"]}
    a = c.post(
        "/api/v1/agents", headers=h, json={"name": "Owen", "role": "outreach", "objective": "x"}
    ).json()["data"]
    return c, h, a


def _put(c, h, a, grants):  # type: ignore[no-untyped-def]
    return c.put(f"/api/v1/agents/{a['id']}/grants", headers=h, json={"grants": grants})


def test_manifest_endpoint(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _agent(api)
    tools = c.get("/api/v1/tools", headers=h).json()["data"]
    assert {t["name"] for t in tools} >= {"knowledge.search", "email.send"}
    assert all({"risk_class", "scopes", "description"} <= t.keys() for t in tools)


def test_grant_replace_and_agent_sees_only_granted(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _agent(api)
    r = _put(c, h, a, [{"tool_name": "knowledge.search"}, {"tool_name": "email.send"}])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["current_version"] == 2
    tools = c.get(f"/api/v1/agents/{a['id']}/tools", headers=h).json()["data"]
    assert sorted(t["name"] for t in tools) == ["email.send", "knowledge.search"]

    r = _put(c, h, a, [{"tool_name": "knowledge.search"}])
    assert [g["tool_name"] for g in r.json()["data"]["grants"]] == ["knowledge.search"]
    tools = c.get(f"/api/v1/agents/{a['id']}/tools", headers=h).json()["data"]
    assert [t["name"] for t in tools] == ["knowledge.search"]
    v = c.get(f"/api/v1/agents/{a['id']}/versions", headers=h).json()["data"]
    assert [x["version"] for x in v] == [3, 2, 1]
    assert [g["tool_name"] for g in v[0]["config"]["grants"]] == ["knowledge.search"]
    assert v[2]["config"]["grants"] == []


def test_default_scopes_are_all_tool_scopes(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _agent(api)
    r = _put(c, h, a, [{"tool_name": "email.send"}])
    (g,) = r.json()["data"]["grants"]
    tool = next(
        t for t in c.get("/api/v1/tools", headers=h).json()["data"] if t["name"] == "email.send"
    )
    assert g["scopes"] == tool["scopes"]


def test_unknown_tool_rejected(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _agent(api)
    r = _put(c, h, a, [{"tool_name": "shell.exec"}])
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"].startswith("grants")


def test_scope_not_in_tool_rejected(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _agent(api)
    r = _put(c, h, a, [{"tool_name": "knowledge.search", "scopes": ["admin:all"]}])
    assert r.status_code == 422


def test_duplicate_tool_rejected(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _agent(api)
    r = _put(c, h, a, [{"tool_name": "lead.read"}, {"tool_name": "lead.read"}])
    assert r.status_code == 422


def test_analyst_cannot_change_grants(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _agent(api)
    viewer = api()
    v = register(viewer, "v@x.test")
    add_member(clean_db, h["X-Tenant-ID"], v["id"], "analyst")
    assert _put(viewer, h, a, [{"tool_name": "lead.read"}]).status_code == 403
    assert viewer.get(f"/api/v1/agents/{a['id']}/tools", headers=h).status_code == 200


def test_cross_tenant_grants_not_found(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _agent(api)
    other = api()
    register(other, "b@x.test")
    hb = {"X-Tenant-ID": create_tenant(other, "B")["id"]}
    assert _put(other, hb, a, [{"tool_name": "lead.read"}]).status_code == 404
    assert other.get(f"/api/v1/agents/{a['id']}/tools", headers=hb).status_code == 404
