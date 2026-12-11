"""FR-LEAD-009: a human override needs a reason, is audited and never rewrites the score."""

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DBAPIError

from tests.conftest import add_member, register
from tests.integration.test_qualification import _qualify, _setup, fixtures_dir  # noqa: F401


def _override(c, h, lead_id, score_id, result="not_qualified",  # type: ignore[no-untyped-def]
              reason="Spoke to them: no budget until 2028."):  # fmt: skip
    return c.post(
        f"/api/v1/leads/{lead_id}/scores/{score_id}/override",
        headers=h,
        json={"result": result, "reason": reason},
    )


def _scored(api):  # type: ignore[no-untyped-def]
    c, h, b, lead, t = _setup(api)
    c.post(f"/api/v1/leads/{lead['id']}/research", headers=h)
    s = _qualify(c, h, lead["id"]).json()["data"]
    return c, h, lead, s, t


def test_override_records_reason_and_effective_result(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, lead, s, _ = _scored(api)
    assert s["result"] == "qualified"
    r = _override(c, h, lead["id"], s["id"])
    assert r.status_code == 201, r.text
    out = r.json()["data"]
    assert out["result"] == "qualified"  # the computed result is never rewritten
    assert out["effective_result"] == "not_qualified"
    assert out["overrides"][0]["reason"] == "Spoke to them: no budget until 2028."
    assert out["overrides"][0]["from_result"] == "qualified"
    detail = c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]
    assert detail["latest_score"]["effective_result"] == "not_qualified"
    assert detail["latest_score"]["result"] == "qualified"
    rows = c.get("/api/v1/leads?result=not_qualified", headers=h).json()["data"]
    assert [x["id"] for x in rows] == [lead["id"]]
    tl = c.get(f"/api/v1/leads/{lead['id']}/timeline", headers=h).json()["data"]
    last = tl[-1]
    assert last["activity_type"] == "lead.score_overridden"
    assert last["details"] == {
        "score_id": s["id"],
        "from": "qualified",
        "to": "not_qualified",
        "reason": "Spoke to them: no budget until 2028.",
    }


def test_override_needs_a_real_reason(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, lead, s, _ = _scored(api)
    for reason in ("", "   no      ", "too short"):
        r = _override(c, h, lead["id"], s["id"], reason=reason)
        assert r.status_code == 422, reason
        assert r.json()["error"]["code"] == "REASON_REQUIRED"
    r = _override(c, h, lead["id"], s["id"], result="needs_research")
    assert r.status_code == 422


def test_override_to_same_effective_result_is_rejected(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, lead, s, _ = _scored(api)
    r = _override(c, h, lead["id"], s["id"], result="qualified")
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "OVERRIDE_UNCHANGED"


def test_override_only_on_latest_score(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, lead, s, _ = _scored(api)
    items = c.get(f"/api/v1/leads/{lead['id']}/research", headers=h).json()["data"]["items"]
    title = next(i for i in items if i["fact_key"] == "job_title")
    c.patch(f"/api/v1/leads/{lead['id']}/research/items/{title['id']}", headers=h,
            json={"status": "rejected"})  # fmt: skip
    newer = _qualify(c, h, lead["id"]).json()["data"]
    assert newer["id"] != s["id"]
    r = _override(c, h, lead["id"], s["id"])
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "SCORE_SUPERSEDED"
    assert _override(c, h, lead["id"], newer["id"]).status_code == 201


def test_qualified_override_moves_stage(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    for f in fixtures_dir.iterdir():
        f.unlink()
    c, h, lead, s, _ = _scored(api)
    assert s["result"] == "needs_research"
    r = _override(c, h, lead["id"], s["id"], result="qualified",
                  reason="Met them at a trade show; confirmed budget and need.")  # fmt: skip
    assert r.status_code == 201
    detail = c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]
    assert detail["stage"]["code"] == "qualified"


def test_sales_member_cannot_override(api, fixtures_dir, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, lead, s, t = _scored(api)
    m = api()
    u = register(m, "m@x.test")
    add_member(clean_db, t["id"], u["id"], "sales_member")
    assert _override(m, h, lead["id"], s["id"]).status_code == 403


def test_wrong_lead_or_unknown_score_is_404(api, fixtures_dir) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, lead, s, _ = _scored(api)
    missing = "00000000-0000-0000-0000-000000000000"
    assert _override(c, h, lead["id"], missing).status_code == 404
    assert _override(c, h, missing, s["id"]).status_code == 404


def test_scores_and_overrides_are_append_only(api, fixtures_dir, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]  # noqa: F811
    c, h, lead, s, _ = _scored(api)
    _override(c, h, lead["id"], s["id"])
    for sql in ("UPDATE lead_scores SET score = 1", "UPDATE score_overrides SET reason = 'x'"):
        with pytest.raises(DBAPIError, match="append-only"), clean_db.begin() as conn:
            conn.execute(text(sql))
