"""FR-CRM-001/003, FR-LEAD-002: leads, contacts, companies, pipeline and timeline."""

from sqlalchemy import Engine, text

from tests.conftest import add_member, create_tenant, register


def _owner(api):  # type: ignore[no-untyped-def]
    c = api()
    user = register(c, "o@x.test")
    t = create_tenant(c)
    return c, {"X-Tenant-ID": t["id"]}, user, t


def _lead(c, h, **kw):  # type: ignore[no-untyped-def]
    body = {
        "full_name": "Asha Rao",
        "email": "Asha@Example.test",
        "company_name": "Acme Pvt Ltd",
        "company_domain": "https://www.acme.example",
        "country": "IN",
        **kw,
    }
    return c.post("/api/v1/leads", headers=h, json=body)


def test_pipeline_has_default_stages(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    stages = c.get("/api/v1/pipeline/stages", headers=h).json()["data"]
    assert [s["code"] for s in stages] == [
        "new",
        "researched",
        "qualified",
        "contacted",
        "engaged",
        "discovery",
        "meeting",
        "opportunity",
        "proposal",
        "won",
        "lost",
        "nurture",
    ]
    assert stages[6]["label"] == "Meeting/Demo"
    # idempotent
    assert len(c.get("/api/v1/pipeline/stages", headers=h).json()["data"]) == 12


def test_create_lead_with_contact_company_provenance_and_activity(api) -> None:  # type: ignore[no-untyped-def]
    c, h, user, _ = _owner(api)
    r = _lead(c, h, phone="98765 43210", title="CTO")
    assert r.status_code == 201, r.text
    lead = r.json()["data"]
    assert lead["stage"] == {"code": "new", "label": "New"}
    assert lead["owner_id"] == user["id"]
    assert lead["contact"]["email"] == "asha@example.test"
    assert lead["contact"]["phone"] == "+919876543210"
    assert lead["company"]["domain"] == "acme.example"
    assert lead["source"]["source_type"] == "manual"
    assert lead["source"]["provenance"]["created_by"] == user["id"]
    tl = c.get(f"/api/v1/leads/{lead['id']}/timeline", headers=h).json()["data"]
    assert [a["activity_type"] for a in tl] == ["lead.created"]


def test_duplicate_contact_is_rejected_with_existing_lead(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    first = _lead(c, h).json()["data"]
    r = _lead(c, h, email=" ASHA@example.TEST ", full_name="Someone Else")
    assert r.status_code == 409
    err = r.json()["error"]
    assert err["code"] == "DUPLICATE_CONTACT"
    assert err["details"][0]["message"] == first["id"]
    r = _lead(c, h, email=None, phone="+91 98765 43210")
    assert r.status_code == 201  # different contact method; phone not yet used
    r = _lead(c, h, email="other@example.test", phone="09876543210")
    assert r.json()["error"]["code"] == "DUPLICATE_CONTACT"


def test_company_reused_by_domain_and_name(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    a = _lead(c, h).json()["data"]
    b = _lead(
        c, h, email="b@example.test", company_name="ACME", company_domain="acme.example"
    ).json()["data"]
    d = _lead(c, h, email="d@example.test", company_name="Acme Ltd", company_domain=None).json()[
        "data"
    ]
    assert a["company"]["id"] == b["company"]["id"] == d["company"]["id"]
    assert len(c.get("/api/v1/companies", headers=h).json()["data"]) == 1


def test_validation_errors(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    r = _lead(c, h, email=None)
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    r = _lead(c, h, email="nope")
    assert r.status_code == 422
    assert r.json()["error"]["details"][0]["field"] == "email"
    assert _lead(c, h, full_name="  ").status_code == 422


def test_stage_and_owner_changes_are_recorded(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _, t = _owner(api)
    m = api()
    member = register(m, "m@x.test")
    add_member(clean_db, t["id"], member["id"], "sales_member")
    lead = _lead(c, h).json()["data"]
    r = c.patch(f"/api/v1/leads/{lead['id']}", headers=h, json={"stage_code": "qualified"})
    assert r.status_code == 200 and r.json()["data"]["stage"]["code"] == "qualified"
    r = c.patch(f"/api/v1/leads/{lead['id']}", headers=h, json={"owner_id": member["id"]})
    assert r.json()["data"]["owner_id"] == member["id"]
    # same stage again: no new activity
    c.patch(f"/api/v1/leads/{lead['id']}", headers=h, json={"stage_code": "qualified"})
    tl = c.get(f"/api/v1/leads/{lead['id']}/timeline", headers=h).json()["data"]
    assert [a["activity_type"] for a in tl] == [
        "lead.created",
        "lead.stage_changed",
        "lead.owner_changed",
    ]
    assert tl[1]["details"] == {"from": "new", "to": "qualified"}
    assert (
        c.patch(f"/api/v1/leads/{lead['id']}", headers=h, json={"stage_code": "bogus"}).json()[
            "error"
        ]["code"]
        == "STAGE_INVALID"
    )


def test_owner_must_be_tenant_member(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    other = api()
    stranger = register(other, "s@x.test")
    lead = _lead(c, h).json()["data"]
    r = c.patch(f"/api/v1/leads/{lead['id']}", headers=h, json={"owner_id": stranger["id"]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "OWNER_INVALID"


def test_roles(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _, t = _owner(api)
    lead = _lead(c, h).json()["data"]
    a = api()
    analyst = register(a, "a@x.test")
    add_member(clean_db, t["id"], analyst["id"], "analyst")
    assert a.get("/api/v1/leads", headers=h).status_code == 200
    assert (
        a.post("/api/v1/leads", headers=h, json={"full_name": "X", "email": "x@x.test"}).status_code
        == 403
    )
    assert (
        a.patch(f"/api/v1/leads/{lead['id']}", headers=h, json={"stage_code": "won"}).status_code
        == 403
    )
    s = api()
    member = register(s, "s@x.test")
    add_member(clean_db, t["id"], member["id"], "sales_member")
    assert (
        s.post("/api/v1/leads", headers=h, json={"full_name": "X", "email": "x@x.test"}).status_code
        == 201
    )


def test_cross_tenant_isolation(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    lead = _lead(c, h).json()["data"]
    o = api()
    register(o, "b@x.test")
    hb = {"X-Tenant-ID": create_tenant(o, "Other")["id"]}
    assert o.get(f"/api/v1/leads/{lead['id']}", headers=hb).status_code == 404
    assert o.get(f"/api/v1/leads/{lead['id']}/timeline", headers=hb).status_code == 404
    assert (
        o.patch(f"/api/v1/leads/{lead['id']}", headers=hb, json={"stage_code": "won"}).status_code
        == 404
    )
    assert o.get("/api/v1/leads", headers=hb).json()["data"] == []
    # same email in another tenant is a different person record
    assert _lead(o, hb).status_code == 201


def test_list_search_filter_paginate(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    for i in range(5):
        _lead(
            c,
            h,
            full_name=f"Person {i}",
            email=f"p{i}@example.test",
            company_name=f"Co {i}",
            company_domain=None,
        )
    lead = _lead(
        c,
        h,
        full_name="Zoë Müller",
        email="zoe@example.test",
        company_name="Bosch",
        company_domain=None,
    ).json()["data"]
    c.patch(f"/api/v1/leads/{lead['id']}", headers=h, json={"stage_code": "engaged"})
    page = c.get("/api/v1/leads?limit=2&offset=0", headers=h).json()
    assert len(page["data"]) == 2 and page["meta"]["total"] == 6

    def names(q: str) -> list[str]:
        data = c.get(f"/api/v1/leads?{q}", headers=h).json()["data"]
        return [x["contact"]["full_name"] for x in data]

    assert names("q=zoë") == ["Zoë Müller"]
    assert names("q=bosch") == ["Zoë Müller"]
    assert names("stage=engaged") == ["Zoë Müller"]
    assert c.get("/api/v1/leads?limit=500", headers=h).status_code == 422


def test_contacts_list(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _, _ = _owner(api)
    _lead(c, h)
    data = c.get("/api/v1/contacts", headers=h).json()["data"]
    assert data[0]["email"] == "asha@example.test"
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT data_classification FROM contacts")).scalar() == "personal"


def test_timeline_is_append_only(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    import pytest
    from sqlalchemy.exc import IntegrityError

    c, h, _, _ = _owner(api)
    _lead(c, h)
    with pytest.raises(IntegrityError), clean_db.begin() as conn:
        conn.execute(text("UPDATE activities SET summary = 'rewritten'"))


def test_members_list_for_owner_picker(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, user, t = _owner(api)
    m = api()
    member = register(m, "m@x.test")
    add_member(clean_db, t["id"], member["id"], "sales_member")
    o = api()
    register(o, "z@x.test")
    create_tenant(o, "Other")
    data = c.get("/api/v1/members", headers=h).json()["data"]
    assert {(x["user_id"], x["role"]) for x in data} == {
        (user["id"], "owner"),
        (member["id"], "sales_member"),
    }
    assert all(set(x) == {"user_id", "display_name", "role"} for x in data)
