"""P2-01/02: products, dated price facts, approved/prohibited claims."""

from datetime import date, timedelta

from sqlalchemy import Engine

from tests.conftest import add_member, create_tenant, register

TODAY = date.today()
PROFILE = {"display_name": "Biz", "industry": "SaaS", "country": "IN", "timezone": "Asia/Kolkata"}


def _biz(api, email: str = "o@x.test"):  # type: ignore[no-untyped-def]
    c = api()
    register(c, email)
    t = create_tenant(c, f"T {email}")
    h = {"X-Tenant-ID": t["id"]}
    b = c.post("/api/v1/businesses", headers=h, json=PROFILE).json()["data"]
    return c, h, b


def _product(c, h, b, name: str = "Platform"):  # type: ignore[no-untyped-def]
    r = c.post(
        f"/api/v1/businesses/{b['id']}/products", headers=h, json={"name": name, "kind": "product"}
    )
    assert r.status_code == 201, r.text
    return r.json()["data"]


def _price(c, h, p, **kw):  # type: ignore[no-untyped-def]
    body = {"label": "Standard", "amount": "1499.00", "currency": "INR", "unit": "per user / month"}
    body.update(kw)
    return c.post(f"/api/v1/products/{p['id']}/prices", headers=h, json=body)


def _facts(c, h, b, on: date = TODAY):  # type: ignore[no-untyped-def]
    r = c.get(f"/api/v1/businesses/{b['id']}/facts?on={on.isoformat()}", headers=h)
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_current_price_in_facts(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b = _biz(api)
    p = _product(c, h, b)
    assert (
        _price(
            c,
            h,
            p,
            valid_from=str(TODAY - timedelta(days=400)),
            valid_to=str(TODAY - timedelta(days=30)),
            amount="999.00",
        ).status_code
        == 201
    )
    assert _price(c, h, p, valid_from=str(TODAY - timedelta(days=29))).status_code == 201
    facts = _facts(c, h, b)
    (prod,) = facts["products"]
    assert prod["pricing_status"] == "CURRENT"
    assert prod["current_price"]["amount"] == "1499.00"
    assert prod["current_price"]["currency"] == "INR"


def test_only_expired_price_is_missing(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b = _biz(api)
    p = _product(c, h, b)
    _price(
        c, h, p, valid_from=str(TODAY - timedelta(days=60)), valid_to=str(TODAY - timedelta(days=1))
    )
    (prod,) = _facts(c, h, b)["products"]
    assert prod == {**prod, "pricing_status": "MISSING", "current_price": None}


def test_product_without_price_is_missing(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b = _biz(api)
    _product(c, h, b)
    assert _facts(c, h, b)["products"][0]["pricing_status"] == "MISSING"


def test_price_validation(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b = _biz(api)
    p = _product(c, h, b)
    r = _price(c, h, p, amount="-1", currency="inr", valid_from="2026-02-01", valid_to="2026-01-01")
    assert r.status_code == 422
    fields = {d["field"] for d in r.json()["error"]["details"]}
    assert {"amount", "currency"} <= fields
    r2 = _price(c, h, p, valid_from="2026-02-01", valid_to="2026-01-01")
    assert r2.status_code == 422
    assert {d["field"] for d in r2.json()["error"]["details"]} == {"valid_to"}


def test_claims_usable_only_when_approved_active_and_current(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b = _biz(api)
    url = f"/api/v1/businesses/{b['id']}/claims"
    base = {"valid_from": str(TODAY - timedelta(days=10))}
    ok = c.post(
        url,
        headers=h,
        json={
            **base,
            "text": "Cuts approval steps",
            "kind": "approved",
            "status": "active",
            "evidence": "Customer study 2026",
        },
    )
    assert ok.status_code == 201, ok.text
    c.post(
        url,
        headers=h,
        json={
            **base,
            "text": "Draft claim",
            "kind": "approved",
            "status": "draft",
            "evidence": "x",
        },
    )
    c.post(
        url,
        headers=h,
        json={
            **base,
            "text": "Old claim",
            "kind": "approved",
            "status": "active",
            "evidence": "x",
            "valid_to": str(TODAY - timedelta(days=1)),
        },
    )
    c.post(
        url,
        headers=h,
        json={**base, "text": "Guaranteed ROI", "kind": "prohibited", "status": "active"},
    )
    facts = _facts(c, h, b)
    assert [x["text"] for x in facts["usable_claims"]] == ["Cuts approval steps"]
    assert [x["text"] for x in facts["prohibited_claims"]] == ["Guaranteed ROI"]

    retire = c.patch(
        f"/api/v1/claims/{ok.json()['data']['id']}", headers=h, json={"status": "retired"}
    )
    assert retire.status_code == 200
    assert _facts(c, h, b)["usable_claims"] == []


def test_approved_claim_requires_evidence(api) -> None:  # type: ignore[no-untyped-def]
    c, h, b = _biz(api)
    r = c.post(
        f"/api/v1/businesses/{b['id']}/claims",
        headers=h,
        json={"text": "Fast", "kind": "approved", "valid_from": str(TODAY)},
    )
    assert r.status_code == 422
    assert {d["field"] for d in r.json()["error"]["details"]} == {"evidence"}


def test_cross_tenant_catalog_is_not_found(api) -> None:  # type: ignore[no-untyped-def]
    a, ha, ba = _biz(api, "a@x.test")
    p = _product(a, ha, ba)
    b, hb, bb = _biz(api, "b@x.test")
    assert b.get(f"/api/v1/products/{p['id']}", headers=hb).status_code == 404
    assert _price(b, hb, p).status_code == 404
    assert b.get(f"/api/v1/businesses/{ba['id']}/facts", headers=hb).status_code == 404
    assert (
        b.post(
            f"/api/v1/businesses/{ba['id']}/products",
            headers=hb,
            json={"name": "X", "kind": "product"},
        ).status_code
        == 404
    )


def test_analyst_reads_but_cannot_write(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, b = _biz(api)
    p = _product(c, h, b)
    viewer = api()
    v = register(viewer, "v@x.test")
    add_member(clean_db, h["X-Tenant-ID"], v["id"], "analyst")
    assert viewer.get(f"/api/v1/products/{p['id']}", headers=h).status_code == 200
    assert _price(viewer, h, p).status_code == 403
    assert (
        viewer.post(
            f"/api/v1/businesses/{b['id']}/products",
            headers=h,
            json={"name": "X", "kind": "product"},
        ).status_code
        == 403
    )
