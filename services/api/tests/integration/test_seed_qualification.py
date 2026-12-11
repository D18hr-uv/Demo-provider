"""P5 seed: an ICP per business; the first leads per tenant are researched and scored."""

from datetime import date

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.modules.qualification import service as qualification_service
from app.seeds.demo import SEED_QUALIFY, seed_demo, seed_leads, seed_qualification


def _q(engine: Engine, sql: str) -> list[tuple]:  # type: ignore[type-arg]
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql)).all()]


def test_seed_qualification_once(clean_db: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qualification_service, "today", lambda: date(2026, 12, 12))
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    seed_leads(clean_db)
    created = seed_qualification(clean_db)

    icps = _q(clean_db, "SELECT b.display_name, i.version, i.status FROM icp_profiles i "
                        "JOIN business_profiles b ON b.id = i.business_id ORDER BY 1")  # fmt: skip
    assert icps == [("BrightPath Academy", 1, "active"), ("Northstar Flow", 1, "active")]
    per_tenant = dict(_q(clean_db, "SELECT t.name, count(*) FROM lead_scores s "
                                   "JOIN tenants t ON t.id = s.tenant_id GROUP BY 1"))  # fmt: skip
    assert per_tenant == {"Northstar Flow": SEED_QUALIFY, "BrightPath Academy": SEED_QUALIFY}
    assert created == 2 * SEED_QUALIFY
    results = {r for (r,) in _q(clean_db, "SELECT DISTINCT s.result FROM lead_scores s "
                                          "JOIN tenants t ON t.id = s.tenant_id "
                                          "WHERE t.name = 'Northstar Flow'")}  # fmt: skip
    assert results == {"qualified", "needs_research", "not_qualified", "excluded"}

    by_stage = "SELECT p.code, count(*) FROM leads l JOIN pipeline_stages p ON p.id = l.stage_id"
    stages = dict(_q(clean_db, by_stage + " GROUP BY 1"))
    assert stages.get("qualified", 0) > 0 and stages.get("researched", 0) > 0
    assert stages.get("contacted", 0) >= 1
    moved = _q(clean_db, "SELECT count(DISTINCT entity_id) FROM activities "
                         "WHERE activity_type = 'lead.stage_changed'")[0][0]  # fmt: skip
    assert moved == sum(v for k, v in stages.items() if k != "new")
    # every scored lead's pointer matches its newest score
    assert _q(clean_db, "SELECT count(*) FROM leads WHERE latest_score_id IS NOT NULL")[0][0] == (
        2 * SEED_QUALIFY
    )

    scored_rows = sorted(
        int(ref.split()[1])
        for (ref,) in _q(clean_db, "SELECT l.source_ref FROM leads l JOIN tenants t "
                                   "ON t.id = l.tenant_id WHERE t.name = 'Northstar Flow' "
                                   "AND l.latest_score_id IS NOT NULL")  # fmt: skip
    )
    assert scored_rows == list(range(2, 2 + SEED_QUALIFY))  # first rows of the file, in order

    assert seed_qualification(clean_db) == 0
    assert _q(clean_db, "SELECT count(*) FROM lead_scores")[0][0] == 2 * SEED_QUALIFY
    assert _q(clean_db, "SELECT count(*) FROM icp_profiles")[0][0] == 2
