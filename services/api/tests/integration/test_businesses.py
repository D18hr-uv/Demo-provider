"""P1-03/04/07, FR-BIZ-001, FR-TEN-003: business profiles with tenant isolation."""

from sqlalchemy import Engine, text

from tests.conftest import add_member, create_tenant, register

PROFILE = {
    "display_name": "Northstar Flow",
    "industry": "SaaS",
    "country": "IN",
    "timezone": "Asia/Kolkata",
    "website": "https://northstar.example",
}


def _setup(api):  # type: ignore[no-untyped-def]
    c = api()
    register(c, "owner@x.test")
    t = create_tenant(c, "Tenant A")
    return c, t, {"X-Tenant-ID": t["id"]}


def test_create_list_get_patch(api) -> None:  # type: ignore[no-untyped-def]
    c, t, h = _setup(api)
    r = c.post("/api/v1/businesses", headers=h, json=PROFILE)
    assert r.status_code == 201, r.text
    b = r.json()["data"]
    assert b["tenant_id"] == t["id"] and b["workspace_id"] == t["default_workspace_id"]
    assert (b["version"], b["status"], b["language"]) == (1, "draft", "en")

    listed = c.get("/api/v1/businesses", headers=h).json()["data"]
    assert [x["id"] for x in listed] == [b["id"]]
    assert c.get(f"/api/v1/businesses/{b['id']}", headers=h).json()["data"]["display_name"] == (
        "Northstar Flow"
    )

    p = c.patch(
        f"/api/v1/businesses/{b['id']}",
        headers=h,
        json={"description": "Fictional", "status": "active"},
    )
    assert p.status_code == 200
    d = p.json()["data"]
    assert (d["version"], d["description"], d["status"]) == (2, "Fictional", "active")


def test_empty_patch_rejected(api) -> None:  # type: ignore[no-untyped-def]
    c, _, h = _setup(api)
    b = c.post("/api/v1/businesses", headers=h, json=PROFILE).json()["data"]
    r = c.patch(f"/api/v1/businesses/{b['id']}", headers=h, json={})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"


def test_field_errors_name_the_field(api) -> None:  # type: ignore[no-untyped-def]
    c, _, h = _setup(api)
    r = c.post("/api/v1/businesses", headers=h, json={**PROFILE, "timezone": "Mars/Base"})
    assert r.status_code == 422
    assert [d["field"] for d in r.json()["error"]["details"]] == ["timezone"]


def test_cross_tenant_isolation(api) -> None:  # type: ignore[no-untyped-def]
    a, _, ha = _setup(api)
    b = api()
    register(b, "intruder@x.test")
    tb = create_tenant(b, "Tenant B")
    hb = {"X-Tenant-ID": tb["id"]}
    biz = a.post("/api/v1/businesses", headers=ha, json=PROFILE).json()["data"]

    assert b.get("/api/v1/businesses", headers=hb).json()["data"] == []
    assert b.get(f"/api/v1/businesses/{biz['id']}", headers=hb).status_code == 404
    r = b.patch(f"/api/v1/businesses/{biz['id']}", headers=hb, json={"display_name": "Pwned"})
    assert r.status_code == 404
    # Using A's tenant header without membership is also 404.
    assert b.get("/api/v1/businesses", headers=ha).status_code == 404
    assert a.get(f"/api/v1/businesses/{biz['id']}", headers=ha).json()["data"]["display_name"] == (
        "Northstar Flow"
    )


def test_cannot_create_in_other_tenants_workspace(api) -> None:  # type: ignore[no-untyped-def]
    a, _, ha = _setup(api)
    b = api()
    register(b, "b@x.test")
    tb = create_tenant(b, "Tenant B")
    r = a.post(
        "/api/v1/businesses",
        headers=ha,
        json={**PROFILE, "workspace_id": tb["default_workspace_id"]},
    )
    assert r.status_code == 404


def test_analyst_can_read_but_not_write(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    owner, _, h = _setup(api)
    analyst = api()
    viewer = register(analyst, "viewer@x.test")
    add_member(clean_db, h["X-Tenant-ID"], viewer["id"], "analyst")
    biz = owner.post("/api/v1/businesses", headers=h, json=PROFILE).json()["data"]
    assert analyst.get(f"/api/v1/businesses/{biz['id']}", headers=h).status_code == 200
    assert analyst.post("/api/v1/businesses", headers=h, json=PROFILE).status_code == 403
    r = analyst.patch(f"/api/v1/businesses/{biz['id']}", headers=h, json={"display_name": "X"})
    assert r.status_code == 403


def test_persists_in_database(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, t, h = _setup(api)
    c.post("/api/v1/businesses", headers=h, json=PROFILE)
    with clean_db.connect() as conn:
        rows = conn.execute(text("SELECT tenant_id, display_name FROM business_profiles")).all()
    assert [(str(r.tenant_id), r.display_name) for r in rows] == [(t["id"], "Northstar Flow")]


def test_null_for_required_field_is_422(api) -> None:  # type: ignore[no-untyped-def]
    c, _, h = _setup(api)
    b = c.post("/api/v1/businesses", headers=h, json=PROFILE).json()["data"]
    r = c.patch(f"/api/v1/businesses/{b['id']}", headers=h, json={"display_name": None})
    assert r.status_code == 422
    assert [d["field"] for d in r.json()["error"]["details"]] == ["display_name"]


def test_optional_field_can_be_cleared(api) -> None:  # type: ignore[no-untyped-def]
    c, _, h = _setup(api)
    b = c.post("/api/v1/businesses", headers=h, json=PROFILE).json()["data"]
    r = c.patch(f"/api/v1/businesses/{b['id']}", headers=h, json={"website": None})
    assert r.status_code == 200
    assert r.json()["data"]["website"] is None
