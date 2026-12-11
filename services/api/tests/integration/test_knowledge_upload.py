"""P3-01/02: upload, local object storage, validation, tenancy."""

import hashlib

from sqlalchemy import Engine

from app.modules.knowledge.validation import EICAR
from tests.conftest import add_member, create_tenant, register, upload

TEXT = b"Northstar Flow replaces spreadsheet approvals with tracked workflows.\n"


def _owner(api, email: str = "o@x.test"):  # type: ignore[no-untyped-def]
    c = api()
    register(c, email)
    t = create_tenant(c, f"T {email}")
    return c, {"X-Tenant-ID": t["id"]}, t


def test_upload_stores_object_by_checksum(api) -> None:  # type: ignore[no-untyped-def]
    c, h, t = _owner(api)
    r = upload(c, h, TEXT, filename="../../etc/overview.txt", title="Overview")
    assert r.status_code == 202, r.text
    s = r.json()["data"]
    sha = hashlib.sha256(TEXT).hexdigest()
    assert (s["title"], s["file_type"], s["original_filename"], s["checksum"]) == (
        "Overview",
        "txt",
        "overview.txt",
        sha,
    )
    assert (s["version"], s["rights_basis"], s["scan_mode"]) == (1, "owned", "SIMULATED")
    assert s["job"]["status"] in {"QUEUED", "RUNNING", "SUCCEEDED"}
    root = c.app.state.settings.storage_dir
    stored = root / "objects" / t["id"] / sha
    assert stored.read_bytes() == TEXT
    listed = c.get("/api/v1/knowledge/sources", headers=h).json()["data"]
    assert [x["id"] for x in listed] == [s["id"]]


def test_rejections(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    cases = [
        (b"MZ\x90\x00binary", "app.pdf", 422, "UNSUPPORTED_FILE_TYPE"),
        (b"", "empty.txt", 422, "EMPTY_FILE"),
        (b"hello " + EICAR, "x.txt", 422, "MALWARE_DETECTED"),
        (b"a" * (10 * 1024 * 1024 + 1), "big.txt", 413, "FILE_TOO_LARGE"),
    ]
    for data, name, status, code in cases:
        r = upload(c, h, data, filename=name)
        assert (r.status_code, r.json()["error"]["code"]) == (status, code), name
    assert c.get("/api/v1/knowledge/sources", headers=h).json()["data"] == []


def test_text_with_pdf_extension_is_judged_by_content(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    r = upload(c, h, TEXT, filename="looks-like.pdf")
    assert r.status_code == 202 and r.json()["data"]["file_type"] == "txt"


def test_form_validation(api) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    r = upload(c, h, TEXT, rights_basis="scraped", title="")
    assert r.status_code == 422
    assert {d["field"] for d in r.json()["error"]["details"]} >= {"rights_basis", "title"}


def test_analyst_cannot_upload(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h, _ = _owner(api)
    v = api()
    u = register(v, "v@x.test")
    add_member(clean_db, h["X-Tenant-ID"], u["id"], "analyst")
    assert upload(v, h, TEXT).status_code == 403
    assert v.get("/api/v1/knowledge/sources", headers=h).status_code == 200


def test_cross_tenant(api) -> None:  # type: ignore[no-untyped-def]
    a, ha, _ = _owner(api, "a@x.test")
    biz = a.post(
        "/api/v1/businesses",
        headers=ha,
        json={"display_name": "A", "industry": "SaaS", "country": "IN", "timezone": "UTC"},
    ).json()["data"]
    s = upload(a, ha, TEXT).json()["data"]
    b, hb, _ = _owner(api, "b@x.test")
    assert b.get(f"/api/v1/knowledge/sources/{s['id']}", headers=hb).status_code == 404
    assert b.get("/api/v1/knowledge/sources", headers=hb).json()["data"] == []
    assert upload(b, hb, TEXT, business_id=biz["id"]).status_code == 404
