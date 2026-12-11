"""FR-LEAD-001/002/006: CSV import — mapping, dry-run, review, idempotent commit, rollback."""

import threading

from sqlalchemy import Engine, text

from tests.conftest import add_member, create_tenant, register, upload_csv

HEADER = "Name,Email,Phone,Company,Website,Country\n"


def _owner(api, email="o@x.test", tenant="Acme"):  # type: ignore[no-untyped-def]
    c = api()
    register(c, email)
    t = create_tenant(c, tenant)
    return c, {"X-Tenant-ID": t["id"]}, t


def _start(c, h, body: str):  # type: ignore[no-untyped-def]
    r = upload_csv(c, h, HEADER + body)
    assert r.status_code == 201, r.text
    imp = r.json()["data"]
    r = c.put(
        f"/api/v1/leads/imports/{imp['id']}/mapping",
        headers=h,
        json={"mapping": imp["suggested_mapping"]},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]


def _rows(c, h, imp_id, outcome=None):  # type: ignore[no-untyped-def]
    q = f"?outcome={outcome}" if outcome else ""
    return c.get(f"/api/v1/leads/imports/{imp_id}/rows{q}", headers=h).json()["data"]


def _commit(c, h, imp_id):  # type: ignore[no-untyped-def]
    return c.post(f"/api/v1/leads/imports/{imp_id}/commit", headers=h)


# --- Task 2: upload, mapping, dry-run -------------------------------------------------------


def test_upload_returns_headers_suggestion_and_sample(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    r = upload_csv(
        c,
        h,
        HEADER + "Asha Rao,asha@example.test,,Acme,acme.example,IN\n",
        filename="../../etc/leads.csv",
    )
    assert r.status_code == 201
    d = r.json()["data"]
    assert d["status"] == "uploaded" and d["row_count"] == 1
    assert d["filename"] == "leads.csv"
    assert d["headers"] == ["Name", "Email", "Phone", "Company", "Website", "Country"]
    assert d["suggested_mapping"]["full_name"] == "Name"
    assert d["sample_rows"][0]["Email"] == "asha@example.test"


def test_upload_limits(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    big = HEADER + ("x" * 1000 + ",a@x.test,,,,\n") * 2200
    r = upload_csv(c, h, big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "FILE_TOO_LARGE"
    r = upload_csv(c, h, b"\x89PNG\r\n\x1a\n\x00\x00", filename="x.csv")
    assert r.status_code == 422 and r.json()["error"]["code"] == "UNSUPPORTED_FILE_TYPE"


def test_mapping_validation(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    imp = upload_csv(c, h, HEADER + "A,a@x.test,,,,\n").json()["data"]
    url = f"/api/v1/leads/imports/{imp['id']}/mapping"
    for bad in (
        {"email": "Email"},
        {"full_name": "Nope"},
        {"full_name": "Name", "email": "Name"},
        {"full_name": "Name", "shoe_size": "Email"},
    ):
        r = c.put(url, headers=h, json={"mapping": bad})
        assert r.status_code == 422 and r.json()["error"]["code"] == "MAPPING_INVALID", bad


def test_dry_run_reports_row_errors_without_writing(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    d = _start(
        c,
        h,
        "Asha Rao,asha@example.test,,Acme,acme.example,IN\n"
        ",nobody@example.test,,,,\n"
        "Bad Email,not-an-email,,,,\n"
        "No Contact,,,,,\n"
        "Bad Phone,,12,,,IN\n"
        '=HYPERLINK("x"),f@example.test,,,,\n',
    )
    assert d["status"] == "previewed"
    assert d["summary"] == {
        "total": 6,
        "new": 2,
        "invalid": 4,
        "duplicate_existing": 0,
        "duplicate_in_file": 0,
        "review": 0,
        "review_undecided": 0,
        "review_create": 0,
    }
    invalid = _rows(c, h, d["id"], "invalid")
    assert [(r["row_no"], r["errors"][0]["code"]) for r in invalid] == [
        (3, "NAME_REQUIRED"),
        (4, "EMAIL_INVALID"),
        (5, "CONTACT_METHOD_REQUIRED"),
        (6, "PHONE_INVALID"),
    ]
    formula = [r for r in _rows(c, h, d["id"]) if r["formula_like"]]
    assert formula[0]["values"]["full_name"] == '=HYPERLINK("x")'
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM leads")).scalar() == 0


def test_roles_and_isolation(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, t = _owner(api)
    imp = upload_csv(c, h, HEADER + "A,a@x.test,,,,\n").json()["data"]
    m = api()
    member = register(m, "m@x.test")
    add_member(clean_db, t["id"], member["id"], "sales_member")
    assert upload_csv(m, h, HEADER + "A,a@x.test,,,,\n").status_code == 403
    assert m.get(f"/api/v1/leads/imports/{imp['id']}", headers=h).status_code == 403
    o, ho, _ = _owner(api, "b@x.test", "Other")
    assert o.get(f"/api/v1/leads/imports/{imp['id']}", headers=ho).status_code == 404
    assert _commit(o, ho, imp["id"]).status_code == 404
    assert o.get("/api/v1/leads/imports", headers=ho).json()["data"] == []


# --- Task 3: duplicates, review, commit, rollback -------------------------------------------


def test_duplicates_in_file_and_existing(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    existing = c.post(
        "/api/v1/leads", headers=h, json={"full_name": "Old Lead", "email": "old@example.test"}
    ).json()["data"]
    d = _start(
        c,
        h,
        "Asha Rao,Asha@Example.test,,,,\n"
        "Asha R,  asha@example.TEST ,,,,\n"
        "Old Person, OLD@example.test,,,,\n"
        "Phone Person,,+91 98765 43210,,,\n"
        "Phone Again,,098765 43210,,,IN\n",
    )
    assert d["summary"]["new"] == 2
    assert d["summary"]["duplicate_in_file"] == 2
    assert d["summary"]["duplicate_existing"] == 1
    dup_existing = _rows(c, h, d["id"], "duplicate_existing")[0]
    assert dup_existing["match"] == {
        "field": "email",
        "lead_id": existing["id"],
        "contact_id": existing["contact"]["id"],
    }
    in_file = _rows(c, h, d["id"], "duplicate_in_file")
    assert [(r["row_no"], r["match"]) for r in in_file] == [
        (3, {"field": "email", "row_no": 2}),
        (6, {"field": "phone", "row_no": 5}),
    ]
    r = _commit(c, h, d["id"])
    assert r.status_code == 200, r.text
    assert r.json()["data"]["summary"]["created"] == 2
    leads = c.get("/api/v1/leads", headers=h).json()
    assert leads["meta"]["total"] == 3


def test_every_imported_lead_has_provenance_and_activity(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    d = _start(
        c,
        h,
        "Asha Rao,asha@example.test,,Acme Pvt Ltd,acme.example,IN\n"
        "Ravi K,ravi@example.test,,ACME,,IN\n",
    )
    done = _commit(c, h, d["id"]).json()["data"]
    assert done["status"] == "committed"
    leads = c.get("/api/v1/leads", headers=h).json()["data"]
    assert {lead["source_ref"] for lead in leads} == {"row 2", "row 3"}
    for lead in leads:
        assert lead["source"]["source_type"] == "csv_import"
        assert lead["source"]["provenance"]["import_id"] == d["id"]
        assert lead["source"]["provenance"]["filename"] == "leads.csv"
        assert len(lead["source"]["provenance"]["sha256"]) == 64
        tl = c.get(f"/api/v1/leads/{lead['id']}/timeline", headers=h).json()["data"]
        assert [a["activity_type"] for a in tl] == ["lead.imported"]
        assert tl[0]["ref_id"] == d["id"]
    assert leads[0]["company"]["id"] == leads[1]["company"]["id"]  # reused by name key


def test_double_commit_is_idempotent(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    d = _start(c, h, "".join(f"P{i},p{i}@example.test,,,,\n" for i in range(20)))
    first = _commit(c, h, d["id"])
    second = _commit(c, h, d["id"])
    assert first.status_code == second.status_code == 200
    assert first.json()["data"]["summary"] == second.json()["data"]["summary"]
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM leads")).scalar() == 20
        assert (
            conn.execute(
                text("SELECT count(*) FROM activities WHERE activity_type='lead.imported'")
            ).scalar()
            == 20
        )


def test_concurrent_commits_create_one_set(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    d = _start(c, h, "".join(f"P{i},p{i}@example.test,,,,\n" for i in range(50)))
    results: list[int] = []
    clients = [api() for _ in range(2)]
    for cl in clients:
        cl.cookies.update(c.cookies)

    def go(cl) -> None:  # type: ignore[no-untyped-def]
        results.append(_commit(cl, h, d["id"]).status_code)

    threads = [threading.Thread(target=go, args=(cl,)) for cl in clients]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert results == [200, 200]
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM leads")).scalar() == 50
        assert conn.execute(text("SELECT count(*) FROM lead_sources")).scalar() == 1


def test_same_email_in_other_tenant_is_new_and_hidden(api) -> None:  # type: ignore[no-untyped-def]
    a, ha, _ = _owner(api)
    a.post("/api/v1/leads", headers=ha, json={"full_name": "Asha", "email": "asha@example.test"})
    b, hb, _ = _owner(api, "b@x.test", "Other")
    d = _start(b, hb, "Asha Rao,asha@example.test,,,,\n")
    assert d["summary"]["new"] == 1 and d["summary"]["duplicate_existing"] == 0
    row = _rows(b, hb, d["id"])[0]
    assert row["match"] is None
    assert _commit(b, hb, d["id"]).status_code == 200


def test_review_candidates_need_decisions(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    c.post(
        "/api/v1/leads",
        headers=h,
        json={
            "full_name": "José Ramírez",
            "email": "jose@acme.example",
            "company_name": "Acme",
            "company_domain": "acme.example",
        },
    )
    d = _start(
        c,
        h,
        "jose ramirez,jose.r@gmail.example,,Acme Ltd,,\n"
        "Priya Shah,priya@beta.example,,Beta,beta.example,\n"
        "PRIYA  SHAH,priya.shah@other.example,,beta,,\n",
    )
    assert d["summary"]["review"] == 2 and d["summary"]["review_undecided"] == 2
    review = _rows(c, h, d["id"], "review")
    assert review[0]["match"]["reason"] == "SAME_NAME_AND_COMPANY"
    assert "lead_id" in review[0]["match"]
    assert review[1]["match"]["row_no"] == 3
    r = _commit(c, h, d["id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "IMPORT_NEEDS_REVIEW"
    url = f"/api/v1/leads/imports/{d['id']}/rows"
    assert c.patch(f"{url}/2", headers=h, json={"decision": "create"}).status_code == 200
    assert c.patch(f"{url}/4", headers=h, json={"decision": "skip"}).status_code == 200
    bad = c.patch(f"{url}/3", headers=h, json={"decision": "create"})
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "ROW_NOT_REVIEWABLE"
    s = _commit(c, h, d["id"]).json()["data"]["summary"]
    assert s["created"] == 2 and s["skipped"] == 1
    names = sorted(
        x["contact"]["full_name"] for x in c.get("/api/v1/leads", headers=h).json()["data"]
    )
    assert names == ["José Ramírez", "Priya Shah", "jose ramirez"]


def test_same_file_warning(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    body = "Asha Rao,asha@example.test,,,,\n"
    d = _start(c, h, body)
    _commit(c, h, d["id"])
    again = upload_csv(c, h, HEADER + body).json()["data"]
    assert again["warnings"][0]["code"] == "SAME_FILE_ALREADY_IMPORTED"
    d2 = c.put(
        f"/api/v1/leads/imports/{again['id']}/mapping",
        headers=h,
        json={"mapping": again["suggested_mapping"]},
    ).json()["data"]
    assert d2["summary"]["duplicate_existing"] == 1 and d2["summary"]["new"] == 0


def test_rollback_removes_untouched_leads_only(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    d = _start(c, h, "A One,a1@example.test,,Acme,acme.example,\nB Two,b2@example.test,,,,\n")
    _commit(c, h, d["id"])
    leads = {x["contact"]["full_name"]: x for x in c.get("/api/v1/leads", headers=h).json()["data"]}
    c.patch(f"/api/v1/leads/{leads['B Two']['id']}", headers=h, json={"stage_code": "qualified"})
    r = c.post(f"/api/v1/leads/imports/{d['id']}/rollback", headers=h)
    assert r.status_code == 200, r.text
    out = r.json()["data"]
    assert out["status"] == "rolled_back"
    assert out["summary"]["rolled_back"] == 1 and out["summary"]["kept"] == 1
    left = [x["contact"]["full_name"] for x in c.get("/api/v1/leads", headers=h).json()["data"]]
    assert left == ["B Two"]
    assert c.get("/api/v1/companies", headers=h).json()["data"] == []
    assert _commit(c, h, d["id"]).status_code == 409
    assert c.post(f"/api/v1/leads/imports/{d['id']}/rollback", headers=h).status_code == 409


def test_commit_rechecks_against_current_data(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    d = _start(c, h, "Asha Rao,asha@example.test,,,,\n")
    c.post("/api/v1/leads", headers=h, json={"full_name": "Asha", "email": "asha@example.test"})
    s = _commit(c, h, d["id"]).json()["data"]["summary"]
    assert s["created"] == 0 and s["duplicate_existing"] == 1


def test_cancel(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    d = _start(c, h, "Asha Rao,asha@example.test,,,,\n")
    assert (
        c.post(f"/api/v1/leads/imports/{d['id']}/cancel", headers=h).json()["data"]["status"]
        == "cancelled"
    )
    assert _commit(c, h, d["id"]).status_code == 409
