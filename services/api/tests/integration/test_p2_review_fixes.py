"""Final-review fixes: bad PATCH input is a 422, never a 500 or a silent rule bypass."""

from datetime import date, timedelta

from tests.conftest import create_tenant, register

TODAY = date.today()


def _setup(api):  # type: ignore[no-untyped-def]
    c = api()
    register(c, "o@x.test")
    h = {"X-Tenant-ID": create_tenant(c)["id"]}
    b = c.post(
        "/api/v1/businesses",
        headers=h,
        json={"display_name": "B", "industry": "SaaS", "country": "IN", "timezone": "UTC"},
    ).json()["data"]
    claim = c.post(
        f"/api/v1/businesses/{b['id']}/claims",
        headers=h,
        json={
            "text": "Fast",
            "kind": "approved",
            "status": "active",
            "evidence": "Study",
            "valid_from": str(TODAY),
        },
    ).json()["data"]
    agent = c.post(
        "/api/v1/agents", headers=h, json={"name": "Owen", "role": "outreach", "objective": "x"}
    ).json()["data"]
    return c, h, claim, agent


def _fields(r):  # type: ignore[no-untyped-def]
    return {d["field"] for d in r.json()["error"]["details"]}


def test_claim_patch_nulls_and_empty_evidence_are_422(api) -> None:  # type: ignore[no-untyped-def]
    c, h, claim, _ = _setup(api)
    url = f"/api/v1/claims/{claim['id']}"
    for body, field in (
        ({"status": None}, "status"),
        ({"evidence": None}, "evidence"),
        ({"evidence": "  "}, "evidence"),
    ):
        r = c.patch(url, headers=h, json=body)
        assert r.status_code == 422, (body, r.status_code)
        assert _fields(r) == {field}


def test_claim_patch_valid_to_before_stored_valid_from_is_422(api) -> None:  # type: ignore[no-untyped-def]
    c, h, claim, _ = _setup(api)
    r = c.patch(
        f"/api/v1/claims/{claim['id']}",
        headers=h,
        json={"valid_to": str(TODAY - timedelta(days=1))},
    )
    assert r.status_code == 422
    assert _fields(r) == {"valid_to"}


def test_agent_patch_nulls_and_empty_disclosure_are_422(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, agent = _setup(api)
    url = f"/api/v1/agents/{agent['id']}"
    for body, field in (
        ({"disclosure": None}, "disclosure"),
        ({"knowledge_scope": None}, "knowledge_scope"),
        ({"disclosure": ""}, "disclosure"),
    ):
        r = c.patch(url, headers=h, json=body)
        assert r.status_code == 422, (body, r.status_code)
        assert _fields(r) == {field}


def test_database_rejections_are_client_errors_not_500(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, agent = _setup(api)
    r = c.put(
        f"/api/v1/agents/{agent['id']}/grants",
        headers=h,
        json={"grants": [{"tool_name": "lead.read", "limits": {"note": "a\u0000b"}}]},
    )
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "VALIDATION_ERROR"
