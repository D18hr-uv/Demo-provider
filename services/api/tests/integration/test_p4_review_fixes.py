"""Final-review fixes for P4."""

from sqlalchemy import Engine, text

from tests.conftest import create_tenant, register, upload_csv

HEADER = "Name,Email,Phone,Company,Website\n"


def _owner(api):  # type: ignore[no-untyped-def]
    c = api()
    register(c, "o@x.test")
    return c, {"X-Tenant-ID": create_tenant(c)["id"]}


def _preview(c, h, body: str):  # type: ignore[no-untyped-def]
    imp = upload_csv(c, h, HEADER + body).json()["data"]
    r = c.put(
        f"/api/v1/leads/imports/{imp['id']}/mapping",
        headers=h,
        json={"mapping": imp["suggested_mapping"]},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]


def test_same_company_name_with_different_domain_is_not_merged(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)

    def post(**kw):  # type: ignore[no-untyped-def]
        r = c.post("/api/v1/leads", headers=h, json={"full_name": "P", **kw})
        return r.json()["data"]

    a = post(email="a@acme.com", company_name="Acme", company_domain="acme.com")
    b = post(email="b@acme.in", company_name="Acme", company_domain="acme.in")
    d = post(email="d@x.test", company_name="Acme Ltd")
    assert a["company"]["id"] != b["company"]["id"]
    assert b["company"]["domain"] == "acme.in"
    assert d["company"]["id"] in {a["company"]["id"], b["company"]["id"]}
    # an existing company with no domain is never silently given one
    e = post(email="e@x.test", company_name="Beta")
    f = post(email="f@x.test", company_name="Beta", company_domain="beta.example")
    assert e["company"]["id"] != f["company"]["id"]
    assert c.get(f"/api/v1/leads/{e['id']}", headers=h).json()["data"]["company"]["domain"] is None


def test_bulk_decision_and_review_create_count(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    rows = "".join(f"P{i},p{i}@a.example,,Co{i},\nP{i},q{i}@b.example,,Co{i},\n" for i in range(3))
    d = _preview(c, h, rows)
    assert d["summary"]["review_undecided"] == 3 and d["summary"]["review_create"] == 0
    url = f"/api/v1/leads/imports/{d['id']}"
    c.patch(f"{url}/rows/3", headers=h, json={"decision": "create"})
    r = c.post(f"{url}/decisions", headers=h, json={"decision": "skip"})
    assert r.status_code == 200, r.text
    s = r.json()["data"]["summary"]
    assert (s["review_undecided"], s["review_create"]) == (0, 1)
    decisions = [
        x["decision"] for x in c.get(f"{url}/rows?outcome=review", headers=h).json()["data"]
    ]
    assert decisions == ["create", "skip", "skip"]  # only undecided rows were changed
    assert c.post(f"{url}/commit", headers=h).json()["data"]["summary"]["created"] == 4


def test_decision_is_cleared_when_the_candidate_changes(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    d = _preview(c, h, "Asha Rao,a1@x.test,,Acme,\nAsha Rao,a2@x.test,,Acme,\n")
    url = f"/api/v1/leads/imports/{d['id']}"
    c.patch(f"{url}/rows/3", headers=h, json={"decision": "create"})
    # an existing contact with the same name and company appears before commit
    c.post(
        "/api/v1/leads",
        headers=h,
        json={"full_name": "Asha Rao", "email": "other@x.test", "company_name": "Acme"},
    )
    r = c.post(f"{url}/commit", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "IMPORT_NEEDS_REVIEW"
    rows = c.get(f"{url}/rows?outcome=review", headers=h).json()["data"]
    assert all(x["decision"] is None for x in rows)


def test_conflicting_write_during_commit_gives_retryable_error(
    api, clean_db: Engine, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    from app.modules.lead_imports import service

    c, h = _owner(api)
    d = _preview(c, h, "Asha Rao,asha@x.test,,,\n")
    tenant_id = h["X-Tenant-ID"]
    real = service._evaluate

    def racing(db, imp):  # type: ignore[no-untyped-def]
        rows = real(db, imp)
        with clean_db.begin() as conn:  # another request wins the race
            conn.execute(
                text(
                    "INSERT INTO contacts (tenant_id, full_name, name_key, email_norm) "
                    "VALUES (:t, 'Other', 'other', 'asha@x.test')"
                ),
                {"t": tenant_id},
            )
        return rows

    monkeypatch.setattr(service, "_evaluate", racing)
    r = c.post(f"/api/v1/leads/imports/{d['id']}/commit", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "IMPORT_DATA_CHANGED"
    monkeypatch.setattr(service, "_evaluate", real)
    s = c.post(f"/api/v1/leads/imports/{d['id']}/commit", headers=h).json()["data"]["summary"]
    assert s["duplicate_existing"] == 1 and s["created"] == 0
