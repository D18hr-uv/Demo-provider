"""FR-BIZ-003, FR-LEAD-008: tenant-configurable, versioned ICP with explicit hard exclusions."""

from sqlalchemy import Engine

from tests.conftest import add_member, create_tenant, register

BUSINESS = {
    "display_name": "Northstar",
    "industry": "Software",
    "country": "IN",
    "timezone": "Asia/Kolkata",
}

ICP = {
    "name": "Ops leaders",
    "company_fit": {
        "industries": ["Logistics", "Manufacturing"],
        "countries": ["IN"],
        "employee_min": 50,
        "employee_max": 500,
    },
    "role": {"title_keywords": ["head of operations", "COO"]},
    "need": {"keywords": ["approval", "workflow"]},
    "exclusions": [
        {"field": "employee_count", "op": "gt", "value": 5000, "reason": "Enterprise via partner"}
    ],
}


def _setup(api):  # type: ignore[no-untyped-def]
    c = api()
    register(c, "o@x.test")
    t = create_tenant(c)
    h = {"X-Tenant-ID": t["id"]}
    b = c.post("/api/v1/businesses", headers=h, json=BUSINESS).json()["data"]
    return c, h, b, t


def _save(c, h, b, body):  # type: ignore[no-untyped-def]
    return c.post(f"/api/v1/businesses/{b['id']}/icp", headers=h, json=body)


def test_no_icp_yet_returns_null(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    r = c.get(f"/api/v1/businesses/{b['id']}/icp", headers=h)
    assert r.status_code == 200
    assert r.json()["data"] is None


def test_save_applies_defaults_and_versions(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    r = _save(c, h, b, ICP)
    assert r.status_code == 201, r.text
    v1 = r.json()["data"]
    assert v1["version"] == 1 and v1["status"] == "active"
    rules = v1["rules"]
    assert rules["weights"] == {
        "company_fit": 30,
        "need": 25,
        "role": 15,
        "timing": 15,
        "commercial": 10,
        "data_confidence": 5,
    }
    assert rules["timing"] == {"window_days": 180}
    assert rules["qualify_threshold"] == 60
    assert rules["company_fit"]["countries"] == ["IN"]

    v2 = _save(c, h, b, {**ICP, "qualify_threshold": 70}).json()["data"]
    assert v2["version"] == 2 and v2["status"] == "active"
    active = c.get(f"/api/v1/businesses/{b['id']}/icp", headers=h).json()["data"]
    assert active["id"] == v2["id"] and active["rules"]["qualify_threshold"] == 70
    versions = c.get(f"/api/v1/businesses/{b['id']}/icp/versions", headers=h).json()["data"]
    assert [(v["version"], v["status"]) for v in versions] == [(2, "active"), (1, "archived")]
    # history is immutable: v1 still holds its own rules
    assert versions[1]["rules"]["qualify_threshold"] == 60


def test_weights_must_sum_to_100(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    body = {**ICP, "weights": {"company_fit": 50, "need": 50, "role": 10}}
    r = _save(c, h, b, body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "WEIGHTS_INVALID"
    body["weights"] = {"company_fit": 50, "need": 50, "role": 0, "timing": 0, "commercial": 0,
                       "data_confidence": 0}  # fmt: skip
    assert _save(c, h, b, body).status_code == 201


def test_sensitive_attribute_is_refused(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    body = {**ICP, "exclusions": [{"field": "gender", "op": "in", "value": ["x"], "reason": "no"}]}
    r = _save(c, h, b, body)
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "SENSITIVE_ATTRIBUTE"
    assert err["details"][0]["field"] == "exclusions[0].field"


def test_personal_identifier_field_is_refused(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    body = {**ICP, "exclusions": [{"field": "email", "op": "in", "value": ["a"], "reason": "no"}]}
    r = _save(c, h, b, body)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "RULE_FIELD_NOT_ALLOWED"


def test_exclusion_operator_must_fit_field(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    bad = [
        {"field": "industry", "op": "gt", "value": 3, "reason": "x"},
        {"field": "employee_count", "op": "in", "value": ["a"], "reason": "x"},
    ]
    for ex in bad:
        r = _save(c, h, b, {**ICP, "exclusions": [ex]})
        assert r.status_code == 422, ex
        assert r.json()["error"]["code"] == "EXCLUSION_INVALID"


def test_unknown_top_level_key_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    assert _save(c, h, b, {**ICP, "age_band": "25-35"}).status_code == 422


def test_employee_range_must_be_ordered(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    body = {**ICP, "company_fit": {"employee_min": 500, "employee_max": 50}}
    assert _save(c, h, b, body).status_code == 422


def test_sales_member_can_read_but_not_manage(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, b, t = _setup(api)
    _save(c, h, b, ICP)
    m = api()
    user = register(m, "m@x.test")
    add_member(clean_db, t["id"], user["id"], "sales_member")
    assert _save(m, h, b, ICP).status_code == 403
    assert m.get(f"/api/v1/businesses/{b['id']}/icp", headers=h).status_code == 200
    mgr = api()
    u2 = register(mgr, "mgr@x.test")
    add_member(clean_db, t["id"], u2["id"], "sales_manager")
    assert _save(mgr, h, b, ICP).status_code == 201


def test_other_tenants_business_is_404(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    _save(c, h, b, ICP)
    other = api()
    register(other, "b@x.test")
    hb = {"X-Tenant-ID": create_tenant(other, "B")["id"]}
    assert other.get(f"/api/v1/businesses/{b['id']}/icp", headers=hb).status_code == 404
    assert _save(other, hb, b, ICP).status_code == 404
    assert other.get(f"/api/v1/businesses/{b['id']}/icp/versions", headers=hb).status_code == 404


def test_weighted_criterion_must_be_configured(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b, _ = _setup(api)
    r = _save(c, h, b, {**ICP, "role": {"title_keywords": []}})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "CRITERION_NOT_CONFIGURED"
    assert err["details"][0]["field"] == "role"
    weights = {"company_fit": 30, "need": 25, "role": 0, "timing": 25, "commercial": 15,
               "data_confidence": 5}  # fmt: skip
    body = {**ICP, "role": {"title_keywords": []}, "weights": weights}
    assert _save(c, h, b, body).status_code == 201
