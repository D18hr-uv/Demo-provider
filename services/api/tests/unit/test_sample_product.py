"""P10-01 local sample product: synthetic data only, a few real UI flows, no outside links."""

import re

from fastapi.testclient import TestClient

from app.sample_product.app import create_app


def _client() -> TestClient:
    return TestClient(create_app())


def test_dashboard_shows_synthetic_kpis_and_no_external_links() -> None:
    r = _client().get("/")
    assert r.status_code == 200 and "Northstar Ops" in r.text
    assert 'data-demo="kpi-open"' in r.text
    assert not re.search(r'(href|src)="https?://', r.text)


def test_approval_flow_changes_state_per_app_instance() -> None:
    c = _client()
    page = c.get("/approvals")
    assert page.status_code == 200 and page.text.count('data-demo="approval-row"') == 5
    first = c.get("/approvals/AP-1001")
    assert "Pending" in first.text and 'data-demo="approve"' in first.text
    done = c.post("/approvals/AP-1001/approve", follow_redirects=True)
    assert done.status_code == 200 and 'data-demo="status">Approved' in done.text
    assert "Pending" in _client().get("/approvals/AP-1001").text  # fresh instance resets


def test_search_filters_synthetic_customers() -> None:
    r = _client().get("/search", params={"q": "kestrel"})
    assert "Kestrel Logistics" in r.text and "Harbor Foods" not in r.text
    r = _client().get("/search", params={"q": "<script>alert(1)</script>"})
    assert "<script>alert(1)</script>" not in r.text


def test_unknown_approval_is_404() -> None:
    assert _client().get("/approvals/AP-9999").status_code == 404
