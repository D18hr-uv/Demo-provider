"""P5 review fixes: rejections stick, overrides survive re-scoring, stale scores are flagged."""

import json

from tests.integration.test_qualification import _qualify, _setup, fixtures_dir  # noqa: F401
from tests.integration.test_research import BASE_FACTS, DOMAIN
from tests.integration.test_score_override import _override


def _items(c, h, lead_id):  # type: ignore[no-untyped-def]
    items = c.get(f"/api/v1/leads/{lead_id}/research", headers=h).json()["data"]["items"]
    return {i["fact_key"]: i for i in items}


def _review(c, h, lead_id, item_id, status):  # type: ignore[no-untyped-def]
    return c.patch(f"/api/v1/leads/{lead_id}/research/items/{item_id}", headers=h,
                   json={"status": status})  # fmt: skip


def test_rejected_fact_stays_rejected_when_its_value_changes(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    emp = _items(c, h, lead["id"])["employee_count"]
    _review(c, h, lead["id"], emp["id"], "rejected")
    changed = [dict(f) for f in BASE_FACTS]
    changed[1]["value"] = 999
    (fixtures_dir / f"{DOMAIN}.json").write_text(json.dumps({"facts": changed}))
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    after = _items(c, h, lead["id"])["employee_count"]
    assert after["status"] == "rejected"
    assert after["value"] == 999


def test_override_is_carried_to_a_new_score(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    for f in fixtures_dir.iterdir():
        f.unlink()
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    s1 = _qualify(c, h, lead["id"]).json()["data"]
    assert s1["result"] == "needs_research"
    _override(c, h, lead["id"], s1["id"], result="qualified",
              reason="Confirmed budget and need on a call.")  # fmt: skip
    title = _items(c, h, lead["id"])["job_title"]
    _review(c, h, lead["id"], title["id"], "verified")  # evidence change -> new score
    r = _qualify(c, h, lead["id"])
    assert r.status_code == 201
    s2 = r.json()["data"]
    assert s2["id"] != s1["id"]
    assert s2["result"] == "needs_research"
    assert s2["effective_result"] == "qualified"
    carried = s2["overrides"][0]
    assert carried["result"] == "qualified" and "Confirmed budget" in carried["reason"]
    assert carried["carried_from_score_id"] == s1["id"]
    detail = c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]
    assert detail["latest_score"]["effective_result"] == "qualified"


def test_override_can_return_to_needs_research(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    for f in fixtures_dir.iterdir():
        f.unlink()
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    s = _qualify(c, h, lead["id"]).json()["data"]
    _override(c, h, lead["id"], s["id"], result="qualified", reason="Mistaken click, sorry.")
    r = _override(c, h, lead["id"], s["id"], result="needs_research",
                  reason="Undoing my mistaken override.")  # fmt: skip
    assert r.status_code == 201, r.text
    assert r.json()["data"]["effective_result"] == "needs_research"


def test_score_flags_evidence_changed_since_scoring(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, _, lead, _ = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    _qualify(c, h, lead["id"])
    scores = lambda: c.get(f"/api/v1/leads/{lead['id']}/scores", headers=h).json()["data"]  # noqa: E731
    assert scores()[0]["evidence_changed"] is False
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)  # unchanged refresh
    assert scores()[0]["evidence_changed"] is False
    need = _items(c, h, lead["id"])["stated_need"]
    rv = _review(c, h, lead["id"], need["id"], "rejected")
    assert rv.status_code == 200, rv.text
    assert scores()[0]["evidence_changed"] is True
    detail = c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]
    assert detail["latest_score"]["evidence_changed"] is True
    _qualify(c, h, lead["id"])
    assert scores()[0]["evidence_changed"] is False
