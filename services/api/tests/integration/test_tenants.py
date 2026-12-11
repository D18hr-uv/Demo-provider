"""FR-TEN-001/002/003/005, P1-02: tenants, membership-based tenant context, permissions."""

import uuid

from sqlalchemy import Engine, text

from tests.conftest import add_member, create_tenant, register


def test_create_tenant_makes_owner_and_default_workspace(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c)
    t = create_tenant(c, "Northstar Flow")
    assert t["name"] == "Northstar Flow"
    assert t["role"] == "owner"
    assert t["default_timezone"] == "Asia/Kolkata" and t["region_code"] == "IN"
    uuid.UUID(t["id"])
    with clean_db.connect() as conn:
        ws = conn.execute(
            text("SELECT id, name FROM workspaces WHERE tenant_id = :t"), {"t": t["id"]}
        ).all()
    assert [(str(w.id), w.name) for w in ws] == [(t["default_workspace_id"], "Main workspace")]
    assert c.get("/api/v1/me").json()["data"]["memberships"] == [
        {"tenant_id": t["id"], "tenant_name": "Northstar Flow", "role": "owner"}
    ]


def test_list_shows_only_own_tenants(api) -> None:  # type: ignore[no-untyped-def]
    a, b = api(), api()
    register(a, "a@x.test")
    register(b, "b@x.test")
    ta = create_tenant(a, "A Co")
    create_tenant(b, "B Co")
    names = [t["name"] for t in a.get("/api/v1/tenants").json()["data"]]
    assert names == ["A Co"]
    assert ta["id"] in {t["id"] for t in a.get("/api/v1/tenants").json()["data"]}


def test_other_users_tenant_is_not_found(api) -> None:  # type: ignore[no-untyped-def]
    a, b = api(), api()
    register(a, "a@x.test")
    register(b, "b@x.test")
    ta = create_tenant(a, "A Co")
    r = b.get(f"/api/v1/tenants/{ta['id']}", headers={"X-Tenant-ID": ta["id"]})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"
    assert "A Co" not in r.text


def test_garbage_tenant_header_is_not_found(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c)
    t = create_tenant(c)
    r = c.get(f"/api/v1/tenants/{t['id']}", headers={"X-Tenant-ID": "not-a-uuid"})
    assert r.status_code == 404


def test_path_and_header_tenant_must_match(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c)
    t1, t2 = create_tenant(c, "One"), create_tenant(c, "Two")
    r = c.get(f"/api/v1/tenants/{t2['id']}", headers={"X-Tenant-ID": t1["id"]})
    assert r.status_code == 404


def test_missing_tenant_header(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c)
    t = create_tenant(c)
    r = c.get(f"/api/v1/tenants/{t['id']}")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "TENANT_REQUIRED"


def test_analyst_cannot_update_tenant(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    owner, analyst = api(), api()
    register(owner, "o@x.test")
    viewer = register(analyst, "v@x.test")
    t = create_tenant(owner)
    add_member(clean_db, t["id"], viewer["id"], "analyst")
    h = {"X-Tenant-ID": t["id"]}
    assert analyst.get(f"/api/v1/tenants/{t['id']}", headers=h).status_code == 200
    r = analyst.patch(f"/api/v1/tenants/{t['id']}", headers=h, json={"name": "Hacked"})
    assert r.status_code == 403
    assert r.json()["error"]["code"] == "FORBIDDEN"


def test_owner_updates_settings_and_id_is_immutable(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c)
    t = create_tenant(c)
    h = {"X-Tenant-ID": t["id"]}
    r = c.patch(
        f"/api/v1/tenants/{t['id']}",
        headers=h,
        json={"name": "Renamed", "default_timezone": "Europe/London", "id": str(uuid.uuid4())},
    )
    assert r.status_code == 200
    d = r.json()["data"]
    assert (d["id"], d["name"], d["default_timezone"]) == (t["id"], "Renamed", "Europe/London")


def test_invalid_timezone_rejected(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c)
    r = c.post("/api/v1/tenants", json={"name": "X", "default_timezone": "Mars/Base"})
    assert r.status_code == 422
    assert {d["field"] for d in r.json()["error"]["details"]} == {"default_timezone"}


def test_tenant_routes_require_auth(api) -> None:  # type: ignore[no-untyped-def]
    assert api().get("/api/v1/tenants").status_code == 401
    assert api().post("/api/v1/tenants", json={"name": "X"}).status_code == 401
