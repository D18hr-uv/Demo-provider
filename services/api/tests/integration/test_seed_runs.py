"""P6 seed: each demo tenant gets one finished agent run and one waiting for approval."""

from datetime import date

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

from app.modules.qualification import service as qualification_service
from app.seeds.demo import seed_demo, seed_leads, seed_qualification, seed_runs


def _q(engine: Engine, sql: str) -> list[tuple]:  # type: ignore[type-arg]
    with engine.connect() as conn:
        return [tuple(r) for r in conn.execute(text(sql)).all()]


RUNS = (
    "SELECT t.name, a.name, r.status FROM agent_runs r JOIN tenants t ON t.id = r.tenant_id "
    "JOIN agents a ON a.id = r.agent_id ORDER BY 1, 2"
)


def test_seed_runs_once(clean_db: Engine, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(qualification_service, "today", lambda: date(2026, 12, 12))
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    seed_leads(clean_db)
    seed_qualification(clean_db)
    assert seed_runs(clean_db) == 4
    assert _q(clean_db, RUNS) == [
        ("BrightPath Academy", "Dev — Follow-up", "waiting_approval"),
        ("BrightPath Academy", "Riya — Qualification", "completed"),
        ("Northstar Flow", "Nia — Research", "completed"),
        ("Northstar Flow", "Owen — Outreach", "waiting_approval"),
    ]
    pending = _q(
        clean_db, "SELECT tool_name FROM approval_requests WHERE status = 'pending' ORDER BY 1"
    )
    assert pending == [("crm.note.create",), ("email.send",)]
    assert _q(clean_db, "SELECT count(*) FROM simulated_outbox") == [(0,)]
    # the runs target qualified leads
    quals = _q(
        clean_db,
        "SELECT DISTINCT l.qualification FROM agent_runs r JOIN leads l ON l.id = r.lead_id",
    )
    assert quals == [("qualified",)]

    assert seed_runs(clean_db) == 0
    assert len(_q(clean_db, RUNS)) == 4


def test_reseed_adds_missing_seed_grants(clean_db: Engine) -> None:
    """Older seeds gave Owen and Dev no lead.read; re-seeding grants it and keeps the rest."""
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    with clean_db.begin() as conn:
        conn.execute(
            text("DELETE FROM agent_tool_grants WHERE tool_name = 'lead.read' AND agent_id IN "
                 "(SELECT id FROM agents WHERE name IN ('Owen — Outreach', 'Dev — Follow-up'))")
        )  # fmt: skip
    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    sql = (
        "SELECT a.name, array_agg(g.tool_name ORDER BY g.tool_name) FROM agents a "
        "JOIN agent_tool_grants g ON g.agent_id = a.id "
        "WHERE a.name IN ('Owen — Outreach', 'Dev — Follow-up') GROUP BY 1 ORDER BY 1"
    )
    rows = _q(clean_db, sql)
    assert rows == [
        ("Dev — Follow-up", ["crm.note.create", "knowledge.search", "lead.read"]),
        ("Owen — Outreach", ["email.send", "knowledge.search", "lead.read"]),
    ]


def test_seed_chat_widgets_once(clean_db: Engine) -> None:
    from app.seeds.demo import seed_chat_widgets

    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    assert seed_chat_widgets(clean_db) == 2
    assert seed_chat_widgets(clean_db) == 0
    assert _q(clean_db, "SELECT count(*) FROM chat_widgets WHERE enabled") == [(2,)]


def test_seed_demos_once(clean_db: Engine) -> None:
    from app.seeds.demo import seed_demos

    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    assert seed_demos(clean_db) == 2
    assert seed_demos(clean_db) == 0
    rows = _q(
        clean_db,
        "SELECT d.status, d.current_version, count(l.id) FROM demo_configs d "
        "JOIN booking_links l ON l.demo_config_id = d.id AND l.revoked_at IS NULL "
        "GROUP BY d.id ORDER BY 1",
    )
    assert rows == [("published", 1, 1), ("published", 1, 1)]
    assert _q(clean_db, "SELECT count(*) FROM availability_schedules") == [(2,)]


def test_seeded_software_demo_has_a_valid_browser_step(clean_db: Engine) -> None:
    """P10: the software demo walks through the sample product's approval flow."""
    from sqlalchemy import select

    from app.modules.demos import service, validation
    from app.modules.demos.models import DemoConfig
    from app.seeds.demo import seed_demos

    with Session(clean_db) as db, db.begin():
        seed_demo(db)
    seed_demos(clean_db)
    with Session(clean_db) as db:
        demo = db.scalars(select(DemoConfig).where(DemoConfig.demo_type == "software")).one()
        steps = service.steps_of(db, demo)
        actions = [a for s in steps for a in (s.config_json or {}).get("actions", [])]
        assert [a["type"] for a in actions] == ["open", "open", "click", "click", "inspect"]
        assert validation.problems(db, demo, steps) == []
        assert demo.current_version is not None
