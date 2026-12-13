"""P8-02 preview (isolated, writes nothing, clearly PREVIEW) and immutable publishing."""

from typing import Any

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.modules.demos.models import DemoEvent, DemoSession, DemoVersion
from tests.demo_helpers import approved_source, create_demo, demo_setup, patch


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def _preview(s: dict[str, Any], demo: dict[str, Any], question: str | None = None) -> Any:
    body = {"question": question} if question else {}
    return s["c"].post(f"/api/v1/demos/{demo['id']}/preview", headers=s["h"], json=body)


def test_preview_answers_from_approved_knowledge(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    src = approved_source(s)
    d = create_demo(s, knowledge_source_ids=[src["id"]])
    r = _preview(s, d, "How much does the Starter plan cost?")
    assert r.status_code == 200, r.text
    p = r.json()["data"]
    assert p["mode"] == "PREVIEW"
    assert "49 euros" in p["answer"]["text"] and p["answer"]["sources"] == [src["title"]]
    assert p["host"]["name"] == s["agent"]["name"]
    assert len(p["steps"]) == 5 and p["knowledge"][0]["title"] == src["title"]
    with Session(clean_db) as db:
        assert db.scalar(select(func.count()).select_from(DemoSession)) == 0
        assert db.scalar(select(func.count()).select_from(DemoEvent)) == 0


def test_preview_abstains_without_evidence(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    p = _preview(s, d, "Do you integrate with SAP?").json()["data"]
    assert p["answer"]["abstained"] is True and p["answer"]["sources"] == []


def test_publish_invalid_lists_problems(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s, host_agent_id=None)
    r = s["c"].post(f"/api/v1/demos/{d['id']}/publish", headers=s["h"])
    assert r.status_code == 422 and r.json()["error"]["code"] == "DEMO_INVALID"
    assert "HOST_MISSING" in [x["code"] for x in r.json()["error"]["details"]]


def test_published_version_is_immutable(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s, objective="Show reporting")
    r = s["c"].post(f"/api/v1/demos/{d['id']}/publish", headers=s["h"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert (d["status"], d["current_version"], d["has_changes"]) == ("published", 1, False)
    with Session(clean_db) as db:
        v1 = db.scalars(select(DemoVersion.snapshot_json)).one()
    assert v1["objective"] == "Show reporting" and v1["host"]["version"] >= 1
    d = patch(s, d, objective="Show billing").json()["data"]
    assert d["has_changes"] is True and d["current_version"] == 1
    with Session(clean_db) as db:
        assert db.scalars(select(DemoVersion.snapshot_json)).one() == v1
    d = s["c"].post(f"/api/v1/demos/{d['id']}/publish", headers=s["h"]).json()["data"]
    assert d["current_version"] == 2 and d["versions"] == [1, 2]
    vs = s["c"].get(f"/api/v1/demos/{d['id']}/versions", headers=s["h"]).json()["data"]
    assert [v["objective"] for v in vs] == ["Show reporting", "Show billing"]
