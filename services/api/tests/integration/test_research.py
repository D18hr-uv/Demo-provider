"""FR-LEAD-004, FR-LEAD-009: research runs collect dated, sourced facts from permitted adapters."""

import json
from pathlib import Path

import pytest
from sqlalchemy import Engine

from app.modules.research import adapters
from tests.conftest import add_member, create_tenant, register

DOMAIN = "kestrel-logistics.example"


def _fixture(tmp: Path, facts: list[dict], domain: str = DOMAIN) -> None:
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / f"{domain}.json").write_text(json.dumps({"domain": domain, "facts": facts}))


BASE_FACTS = [
    {
        "key": "industry",
        "value": "Logistics",
        "source_uri": f"https://{DOMAIN}/about",
        "excerpt": "Kestrel Logistics runs freight and warehousing across India.",
        "observed_at": "2026-10-01",
        "confidence": 0.8,
    },
    {
        "key": "employee_count",
        "value": 240,
        "source_uri": f"https://{DOMAIN}/careers",
        "excerpt": "Join our team of 240 people.",
        "observed_at": "2026-11-15",
        "confidence": 0.7,
    },
    {
        "key": "timing_signal",
        "value": "Hiring an operations excellence manager",
        "source_uri": f"https://{DOMAIN}/careers/ops-excellence",
        "excerpt": "We are hiring an Operations Excellence Manager to modernise approvals.",
        "observed_at": "2026-11-20",
        "confidence": 0.75,
    },
]


@pytest.fixture
def fixtures_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    d = tmp_path / "research"
    monkeypatch.setattr(adapters, "RESEARCH_DIR", d)
    _fixture(d, BASE_FACTS)
    return d


def _setup(api, email: str = "o@x.test"):  # type: ignore[no-untyped-def]
    c = api()
    user = register(c, email)
    t = create_tenant(c)
    h = {"X-Tenant-ID": t["id"]}
    lead = c.post(
        "/api/v1/leads",
        headers=h,
        json={
            "full_name": "Aarav Mehta",
            "email": "aarav@kestrel-logistics.example",
            "title": "Head of Operations",
            "company_name": "Kestrel Logistics",
            "company_domain": DOMAIN,
            "country": "IN",
            "notes": "Asked about approval workflows",
        },
    ).json()["data"]
    return c, h, lead, user, t


def _research(c, h, lead_id):  # type: ignore[no-untyped-def]
    return c.post(f"/api/v1/leads/{lead_id}/research", headers=h)


def _items(c, h, lead_id):  # type: ignore[no-untyped-def]
    return c.get(f"/api/v1/leads/{lead_id}/research", headers=h).json()["data"]["items"]


def test_research_collects_crm_and_synthetic_facts_with_lineage(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, lead, _, _ = _setup(api)
    r = _research(c, h, lead["id"])
    assert r.status_code == 201, r.text
    run = r.json()["data"]
    assert run["status"] == "completed"
    by_name = {a["name"]: a for a in run["adapters"]}
    assert by_name["crm_record"]["status"] == "completed"
    assert by_name["synthetic_web"]["status"] == "completed"
    assert by_name["synthetic_web"]["facts"] == 3

    items = _items(c, h, lead["id"])
    keys = {(i["fact_key"], i["source_class"]) for i in items}
    assert ("job_title", "crm_record") in keys
    assert ("country", "crm_record") in keys
    assert ("company_domain", "crm_record") in keys
    assert ("stated_need", "crm_record") in keys
    assert ("industry", "synthetic_web") in keys
    assert ("employee_count", "synthetic_web") in keys
    emp = next(i for i in items if i["fact_key"] == "employee_count")
    assert emp["value"] == 240
    assert emp["source_uri"] == f"https://{DOMAIN}/careers"
    assert emp["observed_at"] == "2026-11-15"
    assert emp["confidence"] == 0.7
    assert emp["rights_basis"] == "synthetic_demo"
    assert emp["simulated"] is True
    assert emp["status"] == "unverified"
    assert emp["retrieved_at"] and emp["expires_at"] > emp["retrieved_at"]
    title = next(i for i in items if i["fact_key"] == "job_title")
    assert title["value"] == "Head of Operations"
    assert title["rights_basis"] == "customer_upload"
    assert title["simulated"] is False
    assert title["source_uri"].startswith("lead-source:")
    need = next(i for i in items if i["fact_key"] == "stated_need")
    assert need["confidence"] == 0.6
    # never personal identifiers as facts
    assert not {i["fact_key"] for i in items} & {"full_name", "email", "phone", "name"}


def test_research_moves_new_lead_to_researched_with_activity(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, lead, _, _ = _setup(api)
    _research(c, h, lead["id"])
    detail = c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]
    assert detail["stage"]["code"] == "researched"
    tl = c.get(f"/api/v1/leads/{lead['id']}/timeline", headers=h).json()["data"]
    assert [a["activity_type"] for a in tl][-1] == "lead.researched"


def test_unknown_domain_yields_no_fabricated_facts(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    for f in fixtures_dir.iterdir():
        f.unlink()
    c, h, lead, _, _ = _setup(api)
    run = _research(c, h, lead["id"]).json()["data"]
    syn = next(a for a in run["adapters"] if a["name"] == "synthetic_web")
    assert syn["status"] == "completed" and syn["facts"] == 0
    assert {i["source_class"] for i in _items(c, h, lead["id"])} == {"crm_record"}


def test_fixture_with_disallowed_key_is_dropped(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    _fixture(
        fixtures_dir,
        [
            *BASE_FACTS,
            {"key": "religion", "value": "x", "source_uri": "https://a.example/x", "excerpt": "x"},
            {"key": "employee_count", "value": "many", "source_uri": "https://a.example/y"},
        ],
    )
    c, h, lead, _, _ = _setup(api)
    run = _research(c, h, lead["id"]).json()["data"]
    syn = next(a for a in run["adapters"] if a["name"] == "synthetic_web")
    assert syn["facts"] == 3 and syn["dropped"] == 2
    assert "religion" not in {i["fact_key"] for i in _items(c, h, lead["id"])}


def test_adapter_failure_fabricates_nothing_and_withdraws_nothing(  # type: ignore[no-untyped-def]
    api, fixtures_dir, monkeypatch
) -> None:
    c, h, lead, _, _ = _setup(api)
    _research(c, h, lead["id"])
    before = {(i["fact_key"], i["source_uri"]): i["status"] for i in _items(c, h, lead["id"])}

    class Broken:
        name = "synthetic_web"
        version = "broken/1"
        source_class = "synthetic_web"

        def fetch(self, lead):  # type: ignore[no-untyped-def]
            raise RuntimeError("provider down")

    monkeypatch.setattr(adapters, "ADAPTERS", [adapters.ADAPTERS[0], Broken()])
    r = _research(c, h, lead["id"])
    assert r.status_code == 201
    run = r.json()["data"]
    assert run["status"] == "partial"
    syn = next(a for a in run["adapters"] if a["name"] == "synthetic_web")
    assert syn["status"] == "failed" and syn["error_code"] == "ADAPTER_FAILED"
    assert "provider down" not in json.dumps(run)  # internal error text is not exposed
    after = {(i["fact_key"], i["source_uri"]): i["status"] for i in _items(c, h, lead["id"])}
    assert after == before

    monkeypatch.setattr(adapters, "ADAPTERS", [Broken()])
    assert _research(c, h, lead["id"]).json()["data"]["status"] == "failed"


def test_refresh_keeps_review_status_and_rejected_stays_rejected(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, lead, _, _ = _setup(api)
    _research(c, h, lead["id"])
    items = {i["fact_key"]: i for i in _items(c, h, lead["id"])}
    base = f"/api/v1/leads/{lead['id']}/research/items"
    r = c.patch(f"{base}/{items['industry']['id']}", headers=h, json={"status": "verified"})
    assert r.status_code == 200, r.text
    assert r.json()["data"]["status"] == "verified"
    assert r.json()["data"]["reviewed_by"]
    c.patch(f"{base}/{items['timing_signal']['id']}", headers=h, json={"status": "rejected"})

    # employee count changes at the source; others stay the same
    changed = [dict(f) for f in BASE_FACTS]
    changed[1]["value"] = 260
    _fixture(fixtures_dir, changed)
    c.patch(f"{base}/{items['employee_count']['id']}", headers=h, json={"status": "verified"})
    _research(c, h, lead["id"])
    after = {i["fact_key"]: i for i in _items(c, h, lead["id"])}
    assert after["industry"]["status"] == "verified"
    assert after["timing_signal"]["status"] == "rejected"
    assert after["employee_count"]["value"] == 260
    assert after["employee_count"]["status"] == "unverified"
    assert after["employee_count"]["id"] == items["employee_count"]["id"]  # updated in place
    assert len(after) == len(items)


def test_fact_no_longer_returned_is_withdrawn(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, lead, _, _ = _setup(api)
    _research(c, h, lead["id"])
    _fixture(fixtures_dir, BASE_FACTS[:2])
    _research(c, h, lead["id"])
    items = {i["fact_key"]: i for i in _items(c, h, lead["id"])}
    assert items["timing_signal"]["status"] == "withdrawn"
    assert items["industry"]["status"] == "unverified"


def test_review_rejects_bad_status_and_unknown_item(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, lead, _, _ = _setup(api)
    _research(c, h, lead["id"])
    item = _items(c, h, lead["id"])[0]
    base = f"/api/v1/leads/{lead['id']}/research/items"
    assert (
        c.patch(f"{base}/{item['id']}", headers=h, json={"status": "withdrawn"}).status_code == 422
    )
    missing = "00000000-0000-0000-0000-000000000000"
    assert c.patch(f"{base}/{missing}", headers=h, json={"status": "verified"}).status_code == 404


def test_analyst_cannot_run_research_but_can_read(  # type: ignore[no-untyped-def]
    api, fixtures_dir, clean_db: Engine
) -> None:
    c, h, lead, _, t = _setup(api)
    other = api()
    analyst = register(other, "an@x.test")
    add_member(clean_db, t["id"], analyst["id"], "analyst")
    assert _research(other, h, lead["id"]).status_code == 403
    assert other.get(f"/api/v1/leads/{lead['id']}/research", headers=h).status_code == 200


def test_cross_tenant_research_is_404(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]
    c, h, lead, _, _ = _setup(api)
    _research(c, h, lead["id"])
    item = _items(c, h, lead["id"])[0]
    other = api()
    register(other, "b@x.test")
    hb = {"X-Tenant-ID": create_tenant(other, "B")["id"]}
    assert _research(other, hb, lead["id"]).status_code == 404
    assert other.get(f"/api/v1/leads/{lead['id']}/research", headers=hb).status_code == 404
    r = other.patch(
        f"/api/v1/leads/{lead['id']}/research/items/{item['id']}",
        headers=hb,
        json={"status": "verified"},
    )
    assert r.status_code == 404


def test_committed_research_fixtures_are_valid() -> None:
    files = sorted(adapters.RESEARCH_DIR.glob("*.json"))
    assert len(files) >= 8
    for f in files:
        drafts, dropped = adapters.load_fixture(f)
        assert dropped == 0, f.name
        assert drafts, f.name
