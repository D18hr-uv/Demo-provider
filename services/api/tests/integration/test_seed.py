"""P1-06: idempotent demo seed (Northstar Flow, BrightPath Academy)."""

from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.seeds.demo import SEED_EMAIL, seed_demo


def _counts(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        return {
            t: conn.execute(text(f"SELECT count(*) FROM {t}")).scalar_one()
            for t in ("users", "tenants", "memberships", "workspaces", "business_profiles")
        }


def test_seed_is_idempotent(clean_db: Engine) -> None:
    with Session(clean_db) as db, db.begin():
        first = seed_demo(db)
    with Session(clean_db) as db, db.begin():
        second = seed_demo(db)
    assert (first.created, second.created, second.existing) == (2, 0, 2)
    assert _counts(clean_db) == {
        "users": 1,
        "tenants": 2,
        "memberships": 2,
        "workspaces": 2,
        "business_profiles": 2,
    }


def test_seed_puts_each_business_in_its_own_tenant(clean_db: Engine) -> None:
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    with clean_db.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT t.name AS tenant, b.display_name AS biz, b.industry, m.role, u.email_norm "
                "FROM business_profiles b JOIN tenants t ON t.id = b.tenant_id "
                "JOIN memberships m ON m.tenant_id = t.id JOIN users u ON u.id = m.user_id "
                "ORDER BY t.name"
            )
        ).all()
    assert [(r.tenant, r.biz, r.role, r.email_norm) for r in rows] == [
        ("BrightPath Academy", "BrightPath Academy", "owner", SEED_EMAIL),
        ("Northstar Flow", "Northstar Flow", "owner", SEED_EMAIL),
    ]
    assert {r.industry for r in rows} == {"Software (SaaS)", "Education"}


def test_seeded_user_can_sign_in(api) -> None:  # type: ignore[no-untyped-def]
    from app.seeds.demo import SEED_PASSWORD

    c = api()
    with Session(c.app.state.engine) as db, db.begin():
        seed_demo(db)
    r = c.post("/api/v1/auth/login", json={"email": SEED_EMAIL, "password": SEED_PASSWORD})
    assert r.status_code == 200
    assert len(c.get("/api/v1/me").json()["data"]["memberships"]) == 2


def _table_count(engine: Engine, table: str) -> int:
    with engine.connect() as conn:
        return conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one()


def test_seed_adds_catalog_and_agents_idempotently(clean_db: Engine) -> None:
    for _ in range(2):
        with Session(clean_db) as db, db.begin():
            seed_demo(db)
    assert {
        t: _table_count(clean_db, t)
        for t in ("products_services", "price_facts", "claims", "agents")
    } == {
        "products_services": 2,
        "price_facts": 3,
        "claims": 4,
        "agents": 4,
    }
    with clean_db.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT t.name AS tenant, a.name, a.role, a.status, "
                "array_agg(g.tool_name ORDER BY g.tool_name) AS tools "
                "FROM agents a JOIN tenants t ON t.id = a.tenant_id "
                "LEFT JOIN agent_tool_grants g ON g.agent_id = a.id "
                "GROUP BY t.name, a.name, a.role, a.status ORDER BY t.name, a.name"
            )
        ).all()
    assert [(r.tenant, r.name, r.role, r.status, r.tools) for r in rows] == [
        (
            "BrightPath Academy",
            "Dev — Follow-up",
            "follow_up",
            "active",
            ["crm.note.create", "knowledge.search", "lead.read"],
        ),
        (
            "BrightPath Academy",
            "Riya — Qualification",
            "qualification",
            "active",
            ["knowledge.search", "lead.read"],
        ),
        (
            "Northstar Flow",
            "Nia — Research",
            "research",
            "active",
            ["knowledge.search", "lead.read"],
        ),
        (
            "Northstar Flow",
            "Owen — Outreach",
            "outreach",
            "active",
            ["email.send", "knowledge.search", "lead.read"],
        ),
    ]


def test_seeded_facts_use_current_not_expired_price(api) -> None:  # type: ignore[no-untyped-def]
    from app.seeds.demo import SEED_PASSWORD

    c = api()
    with Session(c.app.state.engine) as db, db.begin():
        seed_demo(db)
    c.post("/api/v1/auth/login", json={"email": SEED_EMAIL, "password": SEED_PASSWORD})
    tenant = next(
        m
        for m in c.get("/api/v1/me").json()["data"]["memberships"]
        if m["tenant_name"] == "Northstar Flow"
    )
    h = {"X-Tenant-ID": tenant["tenant_id"]}
    (biz,) = c.get("/api/v1/businesses", headers=h).json()["data"]
    facts = c.get(f"/api/v1/businesses/{biz['id']}/facts", headers=h).json()["data"]
    (product,) = facts["products"]
    assert product["pricing_status"] == "CURRENT"
    assert (product["current_price"]["amount"], product["current_price"]["currency"]) == (
        "1499.00",
        "INR",
    )
    assert [x["text"] for x in facts["prohibited_claims"]] == ["Guaranteed return on investment"]


def test_seed_knowledge_is_processed_approved_and_tenant_scoped(api) -> None:  # type: ignore[no-untyped-def]
    from app.seeds.demo import SEED_PASSWORD, seed_knowledge

    c = api()
    engine, store = c.app.state.engine, c.app.state.object_store
    for _ in range(2):
        with Session(engine) as db, db.begin():
            seed_demo(db)
        seed_knowledge(engine, store)
    c.post("/api/v1/auth/login", json={"email": SEED_EMAIL, "password": SEED_PASSWORD})
    memberships = {
        m["tenant_name"]: m["tenant_id"] for m in c.get("/api/v1/me").json()["data"]["memberships"]
    }
    results = {}
    for name, tenant_id in memberships.items():
        h = {"X-Tenant-ID": tenant_id}
        sources = c.get("/api/v1/knowledge/sources", headers=h).json()["data"]
        assert [s["status"] for s in sources] == ["active"], name
        results[name] = c.post(
            "/api/v1/knowledge/search", headers=h, json={"query": "Is there one-to-one mentoring?"}
        ).json()["data"]["status"]
    assert results == {"BrightPath Academy": "ANSWERED", "Northstar Flow": "ABSTAINED"}

    h = {"X-Tenant-ID": memberships["Northstar Flow"]}
    d = c.post(
        "/api/v1/knowledge/search",
        headers=h,
        json={"query": "How much does Northstar Flow Platform cost per user?"},
    ).json()["data"]
    assert d["evidence"][0]["kind"] == "structured_fact"
    assert "INR 1499.00" in d["answer"]


def test_seeded_workspaces_are_marked_synthetic(clean_db: Engine) -> None:
    """P11: metrics on seeded workspaces are labelled synthetic seed data."""
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    with clean_db.connect() as conn:
        origins = conn.execute(text("SELECT DISTINCT data_origin FROM tenants")).scalars().all()
    assert origins == ["synthetic_seed"]
