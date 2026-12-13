"""P8-01/02 demo configuration API: drafts with revisions, steps, assets, clone, access."""

from typing import Any

import pytest

from tests.conftest import add_member, register
from tests.demo_helpers import PDF, create_demo, demo_setup, patch, upload_asset


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def test_create_has_default_flow_and_recording_off(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    assert d["revision"] == 1 and d["status"] == "draft" and d["current_version"] is None
    assert [x["kind"] for x in d["steps"]] == ["welcome", "discovery", "section", "qa", "closing"]
    assert d["policies"] == {"recording": False, "transcription": False}
    assert "AI" in d["disclosure"]
    lst = s["c"].get("/api/v1/demos", headers=s["h"]).json()["data"]
    assert [x["id"] for x in lst] == [d["id"]]


def test_stale_revision_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    r = patch(s, d, objective="Show reporting")
    assert r.status_code == 200 and r.json()["data"]["revision"] == 2
    r = patch(s, d, objective="Something else")  # still revision 1
    assert r.status_code == 409 and r.json()["error"]["code"] == "STALE_REVISION"


def test_steps_replace_and_reorder(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    steps = [
        {"kind": "welcome", "title": "Hello"},
        {"kind": "section", "title": "Dashboard", "config": {"text": "The overview"}},
        {"kind": "closing", "title": "Thanks"},
    ]
    r = s["c"].put(f"/api/v1/demos/{d['id']}/steps", headers=s["h"], json={"steps": steps})
    assert r.status_code == 200, r.text
    got = r.json()["data"]
    assert [(x["sequence"], x["title"]) for x in got["steps"]] == [
        (1, "Hello"),
        (2, "Dashboard"),
        (3, "Thanks"),
    ]
    assert got["revision"] == 2


def test_asset_rejects_unknown_type(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    r = upload_asset(s, d["id"], b"MZ\x90\x00not an image", "x.png")
    assert r.status_code == 415
    r = upload_asset(s, d["id"], PDF, "deck.pdf")
    assert r.status_code == 201
    a = r.json()["data"]
    assert a["media_type"] == "application/pdf" and a["filename"] == "deck.pdf"
    r = s["c"].get(f"/api/v1/demos/{d['id']}/assets/{a['id']}/content", headers=s["h"])
    assert r.status_code == 200 and r.content == PDF


def test_asset_from_another_demo_is_a_problem(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d1, d2 = create_demo(s), create_demo(s, name="Other")
    a = upload_asset(s, d2["id"]).json()["data"]
    steps = [
        {"kind": "welcome", "title": "Hi"},
        {"kind": "section", "title": "Pic", "config": {"asset_id": a["id"]}},
        {"kind": "closing", "title": "Bye"},
    ]
    r = s["c"].put(f"/api/v1/demos/{d1['id']}/steps", headers=s["h"], json={"steps": steps})
    codes = [p["code"] for p in r.json()["data"]["problems"]]
    assert "ASSET_NOT_IN_DEMO" in codes


def test_url_outside_allowlist_is_a_problem(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s, tools={"allowed_domains": ["demo.brightmail.example.com"]})
    steps = [
        {"kind": "welcome", "title": "Hi"},
        {"kind": "section", "title": "App", "config": {"url": "https://evil.example.org/x"}},
        {"kind": "closing", "title": "Bye"},
    ]
    r = s["c"].put(f"/api/v1/demos/{d['id']}/steps", headers=s["h"], json={"steps": steps})
    assert "URL_NOT_ALLOWED" in [p["code"] for p in r.json()["data"]["problems"]]


def test_other_tenant_cannot_read(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    other = demo_setup(api, email="other@x.test")
    d = create_demo(s)
    r = other["c"].get(f"/api/v1/demos/{d['id']}", headers=other["h"])
    assert r.status_code == 404


def test_sales_member_cannot_create(api, clean_db) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    c2 = api()
    u = register(c2, "m@x.test")
    add_member(clean_db, s["tenant"]["id"], u["id"], "sales_member")
    r = c2.post(
        "/api/v1/demos",
        headers=s["h"],
        json={"business_id": s["business"]["id"], "name": "x", "demo_type": "media"},
    )
    assert r.status_code == 403
    assert c2.get("/api/v1/demos", headers=s["h"]).status_code == 200


def test_clone_copies_steps_not_versions(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    r = s["c"].post(f"/api/v1/demos/{d['id']}/clone", headers=s["h"])
    assert r.status_code == 201
    c: dict[str, Any] = r.json()["data"]
    assert c["name"] == "Product tour (copy)" and c["status"] == "draft"
    assert len(c["steps"]) == 5 and c["current_version"] is None
