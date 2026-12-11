"""Policy decisions are evaluated server-side and every one is recorded."""

from sqlalchemy import Engine, text

from tests.conftest import add_member, create_tenant, register


def _setup(api, email: str = "o@x.test", status: str = "active"):  # type: ignore[no-untyped-def]
    c = api()
    register(c, email)
    h = {"X-Tenant-ID": create_tenant(c, f"T {email}")["id"]}
    a = c.post(
        "/api/v1/agents", headers=h, json={"name": "Owen", "role": "outreach", "objective": "x"}
    ).json()["data"]
    c.put(
        f"/api/v1/agents/{a['id']}/grants",
        headers=h,
        json={"grants": [{"tool_name": "knowledge.search"}]},
    )
    c.patch(f"/api/v1/agents/{a['id']}", headers=h, json={"status": status})
    return c, h, a


def _eval(c, h, a, tool: str, scopes=None):  # type: ignore[no-untyped-def]
    body = {"agent_id": a["id"], "tool_name": tool}
    if scopes is not None:
        body["scopes"] = scopes
    return c.post("/api/v1/governance/evaluate", headers=h, json=body)


def test_allow_and_record(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _setup(api)
    r = _eval(c, h, a, "knowledge.search")
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert (d["outcome"], d["reason_codes"], d["agent_version"]) == ("ALLOW", ["POLICY_PASS"], 3)
    assert len(d["inputs_hash"]) == 64
    listed = c.get(f"/api/v1/governance/decisions?agent_id={a['id']}", headers=h).json()["data"]
    assert [x["id"] for x in listed] == [d["decision_id"]]
    assert listed[0]["tool_name"] == "knowledge.search" and listed[0]["risk_class"] == "read_only"


def test_ungranted_tool_denied_then_approval_once_granted(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _setup(api)
    assert _eval(c, h, a, "email.send").json()["data"]["reason_codes"] == ["TOOL_NOT_GRANTED"]
    c.put(
        f"/api/v1/agents/{a['id']}/grants",
        headers=h,
        json={"grants": [{"tool_name": "knowledge.search"}, {"tool_name": "email.send"}]},
    )
    d = _eval(c, h, a, "email.send").json()["data"]
    assert (d["outcome"], d["reason_codes"]) == ("REQUIRE_APPROVAL", ["APPROVAL_REQUIRED"])


def test_paused_agent_denied_and_recorded(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _setup(api, status="paused")
    d = _eval(c, h, a, "knowledge.search").json()["data"]
    assert (d["outcome"], d["reason_codes"]) == ("DENY", ["AGENT_NOT_ACTIVE"])
    listed = c.get(f"/api/v1/governance/decisions?agent_id={a['id']}", headers=h).json()["data"]
    assert len(listed) == 1


def test_unknown_tool_denied(api) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _setup(api)
    assert _eval(c, h, a, "shell.exec").json()["data"]["reason_codes"] == ["UNKNOWN_TOOL"]


def test_cross_tenant_evaluation_not_found_and_not_recorded(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _setup(api, "a@x.test")
    other, hb, _ = _setup(api, "b@x.test")
    assert _eval(other, hb, a, "knowledge.search").status_code == 404
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM policy_decisions")).scalar() == 0


def test_analyst_reads_but_cannot_evaluate(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _setup(api)
    viewer = api()
    v = register(viewer, "v@x.test")
    add_member(clean_db, h["X-Tenant-ID"], v["id"], "analyst")
    assert _eval(viewer, h, a, "knowledge.search").status_code == 403
    assert viewer.get("/api/v1/governance/decisions", headers=h).status_code == 200


def test_sales_manager_can_evaluate(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, a = _setup(api)
    m = api()
    u = register(m, "m@x.test")
    add_member(clean_db, h["X-Tenant-ID"], u["id"], "sales_manager")
    assert _eval(m, h, a, "knowledge.search").status_code == 200
