"""P10-03 browser actions in Demo Studio: fixed registry, allowed sites only, read-only rule."""

from typing import Any

from tests.demo_helpers import create_demo, demo_setup


def _put(s: dict[str, Any], demo: dict[str, Any], actions: list[dict[str, Any]]) -> Any:
    steps = [
        {"kind": "welcome", "title": "Hi"},
        {"kind": "section", "title": "Product", "config": {"actions": actions}},
        {"kind": "closing", "title": "Bye"},
    ]
    return s["c"].put(f"/api/v1/demos/{demo['id']}/steps", headers=s["h"], json={"steps": steps})


def _codes(r: Any) -> list[str]:
    assert r.status_code == 200, r.text
    return [p["code"] for p in r.json()["data"]["problems"]]


def test_sandbox_actions_are_valid(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    r = _put(
        s,
        d,
        [
            {"type": "open", "url": "http://127.0.0.1:8300/approvals", "label": "Approvals"},
            {"type": "click", "target": "[data-demo=open-AP-1001]", "label": "the first request"},
            {"type": "fill", "target": "[data-demo=search]", "value": "Kestrel", "label": "search"},
            {"type": "inspect", "target": "[data-demo=status]", "label": "the status"},
        ],
    )
    assert not [c for c in _codes(r) if c.startswith(("ACTION", "TOO_MANY", "FILL"))]
    saved = r.json()["data"]["steps"][1]["config"]["actions"]
    assert [a["type"] for a in saved] == ["open", "click", "fill", "inspect"]


def test_open_outside_allowlist_is_a_problem(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s, tools={"allowed_domains": ["demo.acme.example"]})
    r = _put(s, d, [{"type": "open", "url": "http://169.254.169.254/", "label": "x"}])
    assert "ACTION_URL_NOT_ALLOWED" in _codes(r)


def test_too_many_actions_is_a_problem(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    many = [{"type": "inspect", "target": "h1", "label": "title"}] * 11
    assert "TOO_MANY_ACTIONS" in _codes(_put(s, d, many))


def test_fill_on_a_real_site_needs_read_only_off(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s, tools={"allowed_domains": ["demo.acme.example"], "read_only": True})
    r = _put(
        s,
        d,
        [
            {"type": "open", "url": "https://demo.acme.example/", "label": "home"},
            {"type": "fill", "target": "input", "value": "x", "label": "box"},
        ],
    )
    assert "FILL_NOT_READ_ONLY" in _codes(r)


def test_unknown_action_type_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    s = demo_setup(api)
    d = create_demo(s)
    r = _put(s, d, [{"type": "run_js", "code": "alert(1)"}])
    assert r.status_code == 422
