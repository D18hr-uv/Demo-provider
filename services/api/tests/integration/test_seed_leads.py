"""P4-07: synthetic lead dataset — committed files match the generator; seed imports them once."""

import uuid

from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from app.modules.lead_imports import service as imports
from app.modules.tenants.dependencies import TenantContext
from app.modules.tenants.models import Membership, Tenant
from app.seeds import gen_leads
from app.seeds.demo import SEED_EMAIL, seed_demo, seed_leads


def test_committed_files_match_generator() -> None:
    for path, content in gen_leads.build().items():
        assert (gen_leads.LEADS_DIR / path).read_text(encoding="utf-8") == content, path


def _counts(engine: Engine) -> dict[str, int]:
    with engine.connect() as conn:
        return dict(
            conn.execute(
                text(
                    "SELECT t.name, count(l.id) FROM tenants t "
                    "LEFT JOIN leads l ON l.tenant_id = t.id "
                    "GROUP BY t.name"
                )
            ).all()
        )


def test_seed_leads_once_with_provenance_and_pipeline(clean_db: Engine) -> None:
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    first = seed_leads(clean_db)
    counts = _counts(clean_db)
    assert first == counts["Northstar Flow"] + counts["BrightPath Academy"]
    assert counts["Northstar Flow"] >= 20 and counts["BrightPath Academy"] >= 20
    assert seed_leads(clean_db) == 0
    assert _counts(clean_db) == counts
    with clean_db.connect() as conn:
        assert (
            conn.execute(
                text(
                    "SELECT count(*) FROM leads l JOIN lead_sources s ON s.id = l.source_id "
                    "WHERE s.source_type <> 'csv_import' OR l.source_ref IS NULL"
                )
            ).scalar()
            == 0
        )
        stages = dict(
            conn.execute(
                text(
                    "SELECT p.code, count(*) FROM leads l "
                    "JOIN pipeline_stages p ON p.id = l.stage_id "
                    "GROUP BY p.code"
                )
            ).all()
        )
        assert stages.get("qualified", 0) > 0 and stages.get("researched", 0) > 0
        moved = conn.execute(
            text("SELECT count(*) FROM activities WHERE activity_type = 'lead.stage_changed'")
        ).scalar()
        assert moved == sum(v for k, v in stages.items() if k != "new")


def test_mixed_100_dry_run_matches_expected_report(clean_db: Engine) -> None:
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    seed_leads(clean_db)
    data = (gen_leads.LEADS_DIR / "demo-mixed-100.csv").read_bytes()
    with Session(clean_db) as db, db.begin():
        tenant_id, user_id = db.execute(
            select(Tenant.id, Membership.user_id)
            .join(Membership, Membership.tenant_id == Tenant.id)
            .where(Tenant.name == "Northstar Flow")
        ).one()
        ctx = TenantContext(tenant_id=tenant_id, user_id=user_id, role="owner")
        imp = imports.create_import(db, ctx, data, "demo-mixed-100.csv", None)
        out = imports.set_mapping(db, ctx, imp.id, imp.suggested_mapping)
    assert out.row_count == 100
    assert {k: out.summary[k] for k in gen_leads.EXPECTED_MIXED} == gen_leads.EXPECTED_MIXED
    assert isinstance(uuid.UUID(str(out.id)), uuid.UUID)
    assert SEED_EMAIL
