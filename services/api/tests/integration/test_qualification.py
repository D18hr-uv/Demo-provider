"""FR-LEAD-008/009: qualify a lead against the active ICP; stored, explained, repeatable scores."""

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.modules.qualification import service as qualification_service
from app.modules.research import adapters
from tests.conftest import add_member, create_tenant, register
from tests.integration.test_icp import BUSINESS, ICP
from tests.integration.test_research import BASE_FACTS, DOMAIN


@pytest.fixture
def fixtures_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "research"
    d.mkdir()
    monkeypatch.setattr(adapters, "RESEARCH_DIR", d)
    facts = [
        *BASE_FACTS,
        {
            "key": "budget_signal",
            "value": "likely",
            "source_uri": f"https://{DOMAIN}/news",
            "excerpt": "Growth round closed.",
            "observed_at": "2026-11-01",
            "confidence": 0.6,
        },
    ]
    (d / f"{DOMAIN}.json").write_text(json.dumps({"facts": facts}))
    monkeypatch.setattr(qualification_service, "today", lambda: date(2026, 12, 1))
    return d


def _lead(c, h, business_id=None, **kw):  # type: ignore[no-untyped-def]
    body = {
        "full_name": "Aarav Mehta",
        "email": "aarav@kestrel-logistics.example",
        "title": "Head of Operations",
        "company_name": "Kestrel Logistics",
        "company_domain": DOMAIN,
        "country": "IN",
        "notes": "Asked about approval workflows",
        "business_id": business_id,
        **kw,
    }
    r = c.post("/api/v1/leads", headers=h, json=body)
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _setup(api, with_icp: bool = True):  # type: ignore[no-untyped-def]
    c = api()
    register(c, "o@x.test")
    t = create_tenant(c)
    h = {"X-Tenant-ID": t["id"]}
    b = c.post("/api/v1/businesses", headers=h, json=BUSINESS).json()["data"]
    if with_icp:
        r = c.post(f"/api/v1/businesses/{b['id']}/icp", headers=h, json=ICP)
        assert r.status_code == 201, r.text
    lead = _lead(c, h, b["id"])
    return c, h, b, lead, t


def _qualify(c, h, lead_id):  # type: ignore[no-untyped-def]
    return c.post(f"/api/v1/leads/{lead_id}/qualify", headers=h)


def test_qualify_after_research_is_explained_and_stored(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    r = _qualify(c, h, lead["id"])
    assert r.status_code == 201, r.text
    s = r.json()["data"]
    assert s["result"] == "qualified" and s["effective_result"] == "qualified"
    assert s["scale"] == 100 and 60 <= s["score"] <= 100
    assert s["rule_version"] == 1 and s["engine_version"] == "score-engine/1"
    assert 0 < s["confidence"] <= 1
    codes = [cr["code"] for cr in s["criteria"]]
    assert codes == ["company_fit", "need", "role", "timing", "commercial", "data_confidence"]
    role = next(cr for cr in s["criteria"] if cr["code"] == "role")
    assert role["status"] == "matched" and role["points"] == 15.0
    assert role["evidence"][0]["source_uri"].startswith("lead-source:")
    timing = next(cr for cr in s["criteria"] if cr["code"] == "timing")
    assert timing["evidence"][0]["observed_at"] == "2026-11-20"
    assert timing["evidence"][0]["retrieved_at"]
    assert s["input_hash"] and len(s["input_hash"]) == 64

    detail = c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]
    assert detail["stage"]["code"] == "qualified"
    assert detail["latest_score"]["id"] == s["id"]
    assert detail["latest_score"]["effective_result"] == "qualified"
    tl = c.get(f"/api/v1/leads/{lead['id']}/timeline", headers=h).json()["data"]
    last = tl[-1]
    assert last["activity_type"] == "lead.qualified"
    assert str(s["score"]) in last["summary"]


def test_requalify_with_same_input_returns_the_same_score(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    first = _qualify(c, h, lead["id"]).json()["data"]
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)  # refresh, nothing changed
    again = _qualify(c, h, lead["id"])
    assert again.status_code == 200
    assert again.json()["data"]["id"] == first["id"]
    history = c.get(f"/api/v1/leads/{lead['id']}/scores", headers=h).json()["data"]
    assert len(history) == 1


def test_new_evidence_appends_a_new_score(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    first = _qualify(c, h, lead["id"]).json()["data"]
    items = c.get(f"/api/v1/leads/{lead['id']}/research", headers=h).json()["data"]["items"]
    title = next(i for i in items if i["fact_key"] == "job_title")
    c.patch(
        f"/api/v1/leads/{lead['id']}/research/items/{title['id']}",
        headers=h,
        json={"status": "rejected"},
    )
    second = _qualify(c, h, lead["id"])
    assert second.status_code == 201
    s2 = second.json()["data"]
    role = next(cr for cr in s2["criteria"] if cr["code"] == "role")
    assert role["status"] == "missing"
    history = c.get(f"/api/v1/leads/{lead['id']}/scores", headers=h).json()["data"]
    assert [x["id"] for x in history] == [s2["id"], first["id"]]


def test_crm_only_evidence_needs_research_not_rejection(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    for f in fixtures_dir.iterdir():
        f.unlink()
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    s = _qualify(c, h, lead["id"]).json()["data"]
    assert s["result"] == "needs_research"
    assert any(m.get("criterion") == "timing" for m in s["missing"])
    detail = c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]
    assert detail["stage"]["code"] == "researched"  # not moved to qualified


def test_icp_not_configured(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, _, lead, _ = _setup(api, with_icp=False)
    r = _qualify(c, h, lead["id"])
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "ICP_NOT_CONFIGURED"


def test_lead_without_business_uses_the_only_active_icp(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _, _ = _setup(api)
    lead = _lead(c, h, None, email="other@kestrel-logistics.example")
    assert _qualify(c, h, lead["id"]).status_code == 201


def test_list_shows_latest_score_and_filters_by_result(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, b, lead, _ = _setup(api)
    other = _lead(c, h, b["id"], email="x@y.example", company_domain="unknown.example",
                  title="Intern", notes=None)  # fmt: skip
    _qualify(c, h, lead["id"])  # no research yet -> crm facts absent -> needs research
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    _qualify(c, h, lead["id"])
    rows = c.get("/api/v1/leads", headers=h).json()["data"]
    by_id = {r["id"]: r for r in rows}
    assert by_id[lead["id"]]["latest_score"]["result"] == "qualified"
    assert by_id[other["id"]]["latest_score"] is None
    q = c.get("/api/v1/leads?result=qualified", headers=h).json()
    assert [r["id"] for r in q["data"]] == [lead["id"]] and q["meta"]["total"] == 1
    unscored = c.get("/api/v1/leads?result=unscored", headers=h).json()["data"]
    assert [r["id"] for r in unscored] == [other["id"]]
    assert c.get("/api/v1/leads?result=bogus", headers=h).status_code == 422


def test_analyst_cannot_qualify(api, fixtures_dir, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _, lead, t = _setup(api)
    a = api()
    u = register(a, "an@x.test")
    add_member(clean_db, t["id"], u["id"], "analyst")
    assert _qualify(a, h, lead["id"]).status_code == 403
    assert a.get(f"/api/v1/leads/{lead['id']}/scores", headers=h).status_code == 200


def test_cross_tenant_qualify_is_404(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, _, lead, _ = _setup(api)
    o = api()
    register(o, "b@x.test")
    hb = {"X-Tenant-ID": create_tenant(o, "B")["id"]}
    assert _qualify(o, hb, lead["id"]).status_code == 404
    assert o.get(f"/api/v1/leads/{lead['id']}/scores", headers=hb).status_code == 404


def test_automatic_stage_moves_are_recorded_as_stage_changes(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    _qualify(c, h, lead["id"])
    tl = c.get(f"/api/v1/leads/{lead['id']}/timeline", headers=h).json()["data"]
    moves = [a["details"] for a in tl if a["activity_type"] == "lead.stage_changed"]
    assert moves == [{"from": "new", "to": "researched"}, {"from": "researched", "to": "qualified"}]
