"""P7-07 suppression API (POST /api/v1/suppression) and opt-out state on the lead."""

import pytest
from sqlalchemy import Engine

from tests.conftest import add_member, register
from tests.orchestration_helpers import setup


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def test_record_opt_out_for_lead(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    c, h, lead = s["c"], s["h"], s["lead"]
    assert c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]["suppressed"] is False
    r = c.post(
        "/api/v1/suppression", headers=h, json={"lead_id": lead["id"], "reason": "objection"}
    )
    assert r.status_code == 201, r.text
    assert r.json()["data"]["records_written"] == 2
    assert c.get(f"/api/v1/leads/{lead['id']}", headers=h).json()["data"]["suppressed"] is True
    listed = c.get("/api/v1/suppression", headers=h).json()["data"]
    assert {x["reason"] for x in listed} == {"objection"}
    assert listed[0]["contact_name"] == "Aarav Mehta"
    assert "aarav" not in str(listed).lower().replace("aarav mehta", "")  # no raw address


def test_sales_member_cannot_record_opt_out(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    c2 = api()
    u = register(c2, "m@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_member")
    r = c2.post(
        "/api/v1/suppression", headers=s["h"], json={"lead_id": s["lead"]["id"], "reason": "manual"}
    )
    assert r.status_code == 403
