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
