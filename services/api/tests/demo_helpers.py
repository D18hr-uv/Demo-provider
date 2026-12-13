"""Shared helpers for P8 Demo Studio tests."""

from typing import Any

from tests.conftest import upload
from tests.orchestration_helpers import agent, setup

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
PDF = b"%PDF-1.4\n" + b"x" * 64
FAQ = (
    b"Pricing\n\nThe Starter plan costs 49 euros per month and includes five seats.\n\n"
    b"Support\n\nSupport is available by email on weekdays from 9 to 5."
)


def demo_setup(api, **kw: Any) -> dict[str, Any]:  # type: ignore[no-untyped-def]
    s = setup(api, **kw)
    s["agent"] = agent(s, "demo_host")
    return s


def approved_source(s: dict[str, Any], content: bytes = FAQ) -> dict[str, Any]:
    src = upload(s["c"], s["h"], content, business_id=s["business"]["id"]).json()["data"]
    r = s["c"].post(f"/api/v1/knowledge/sources/{src['id']}/approve", headers=s["h"])
    assert r.status_code == 200, r.text
    return r.json()["data"]  # type: ignore[no-any-return]


def create_demo(s: dict[str, Any], **kw: Any) -> dict[str, Any]:
    body = {
        "business_id": s["business"]["id"],
        "name": "Product tour",
        "demo_type": "software",
        "duration_minutes": 30,
        "host_agent_id": s["agent"]["id"],
        **kw,
    }
    r = s["c"].post("/api/v1/demos", headers=s["h"], json=body)
    assert r.status_code == 201, r.text
    return r.json()["data"]  # type: ignore[no-any-return]


def patch(s: dict[str, Any], demo: dict[str, Any], **fields: Any) -> Any:
    return s["c"].patch(
        f"/api/v1/demos/{demo['id']}",
        headers=s["h"],
        json={"revision": demo["revision"], **fields},
    )


def upload_asset(s: dict[str, Any], demo_id: str, data: bytes = PNG, name: str = "a.png") -> Any:
    return s["c"].post(
        f"/api/v1/demos/{demo_id}/assets",
        headers=s["h"],
        files={"file": (name, data, "application/octet-stream")},
    )


def published_demo(s: dict[str, Any], **kw: Any) -> dict[str, Any]:
    d = create_demo(s, **kw)
    r = s["c"].post(f"/api/v1/demos/{d['id']}/publish", headers=s["h"])
    assert r.status_code == 200, r.text
    return r.json()["data"]  # type: ignore[no-any-return]


def schedule(s: dict[str, Any], demo: dict[str, Any], start: str, **kw: Any) -> Any:
    body = {"start_at": start, "timezone": "Europe/London", **kw}
    return s["c"].post(f"/api/v1/demos/{demo['id']}/sessions", headers=s["h"], json=body)


ALL_WEEK = {d: [["00:00", "24:00"]] for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}


def open_all_week(s: dict[str, Any], **kw: Any) -> None:
    body = {
        "timezone": "Europe/London",
        "weekly": ALL_WEEK,
        "buffer_minutes": 0,
        "min_notice_minutes": 60,
        "booking_window_days": 14,
        **kw,
    }
    r = s["c"].put("/api/v1/scheduling/availability", headers=s["h"], json=body)
    assert r.status_code == 200, r.text


def booking_link(s: dict[str, Any], demo: dict[str, Any]) -> str:
    r = s["c"].post(f"/api/v1/demos/{demo['id']}/booking-link", headers=s["h"])
    assert r.status_code == 201, r.text
    return r.json()["data"]["url"].rsplit("/", 1)[1]  # type: ignore[no-any-return]


def book(visitor: Any, key: str, start: str, idem: str = "idem-0001", **kw: Any) -> Any:
    body = {"start_at": start, "name": "Ana Silva", "email": "ana@visitor.example.com", **kw}
    body.setdefault("timezone", "Europe/Lisbon")
    return visitor.post(f"/api/v1/public/book/{key}", headers={"Idempotency-Key": idem}, json=body)
