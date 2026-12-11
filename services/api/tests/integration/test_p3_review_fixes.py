"""Final-review fixes for P3: jobs always finish, junk text can't crowd out evidence,
price facts need a product match, parser resources are bounded."""

import io
import zipfile
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, text

from tests.conftest import create_tenant, register, upload


def _owner(api):  # type: ignore[no-untyped-def]
    c = api()
    register(c, "o@x.test")
    return c, {"X-Tenant-ID": create_tenant(c)["id"]}


def _source(c, h, sid):  # type: ignore[no-untyped-def]
    return c.get(f"/api/v1/knowledge/sources/{sid}", headers=h).json()["data"]


def _approve(c, h, content: bytes, **kw):  # type: ignore[no-untyped-def]
    s = upload(c, h, content, **kw).json()["data"]
    assert c.post(f"/api/v1/knowledge/sources/{s['id']}/approve", headers=h).status_code == 200
    return s


def test_unexpected_error_fails_the_job_instead_of_hanging(api, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import app.modules.knowledge.jobs as jobs

    def boom(*_a, **_k):  # type: ignore[no-untyped-def]
        raise RuntimeError("unexpected")

    monkeypatch.setattr(jobs, "chunk_pages", boom)
    c, h = _owner(api)
    s = upload(c, h, b"Some text").json()["data"]
    got = _source(c, h, s["id"])
    assert (got["status"], got["error_code"]) == ("failed", "PROCESSING_FAILED")
    assert (got["job"]["status"], got["job"]["error_code"]) == ("FAILED", "PROCESSING_FAILED")


def test_nul_characters_from_parsers_are_removed(api, monkeypatch, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    import app.modules.knowledge.jobs as jobs

    monkeypatch.setattr(jobs, "extract", lambda *_a, **_k: [(1, "Hello\x00 world mentoring")])
    c, h = _owner(api)
    s = upload(c, h, b"placeholder").json()["data"]
    assert _source(c, h, s["id"])["status"] == "ready"
    with clean_db.connect() as conn:
        assert conn.execute(text("SELECT text FROM knowledge_chunks")).scalar() == (
            "Hello world mentoring"
        )


def test_worker_requeues_stale_running_jobs(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.modules.knowledge.worker import run_pending

    c, h = _owner(api)
    c.app.state.run_knowledge_job = None
    s = upload(c, h, b"Text about onboarding workshops.").json()["data"]
    with clean_db.begin() as conn:
        conn.execute(
            text(
                "UPDATE knowledge_jobs SET status='RUNNING', stage='embed', attempts=1, "
                "started_at=:t"
            ),
            {"t": datetime.now(UTC) - timedelta(hours=1)},
        )
    assert run_pending(clean_db, c.app.state.object_store) == 1
    got = _source(c, h, s["id"])
    assert got["status"] == "ready" and got["job"]["attempts"] == 2


def test_text_without_searchable_words_cannot_crowd_out_evidence(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    _approve(c, h, b"Refunds are issued within fourteen days of a cancellation request.")
    filler = "\n\n".join(["the and of to a in is it " * 100] * 40).encode()
    _approve(c, h, filler, title="Filler")
    d = c.post(
        "/api/v1/knowledge/search",
        headers=h,
        json={"query": "How are refunds issued after cancellation?"},
    ).json()["data"]
    assert d["status"] == "ANSWERED" and "Refunds" in d["evidence"][0]["text"]


def test_price_question_for_unknown_product_abstains(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    biz = c.post(
        "/api/v1/businesses",
        headers=h,
        json={"display_name": "N", "industry": "SaaS", "country": "IN", "timezone": "UTC"},
    ).json()["data"]
    p = c.post(
        f"/api/v1/businesses/{biz['id']}/products",
        headers=h,
        json={"name": "Northstar Flow Platform", "kind": "product"},
    ).json()["data"]
    c.post(
        f"/api/v1/products/{p['id']}/prices",
        headers=h,
        json={
            "label": "Standard",
            "amount": "1499.00",
            "currency": "INR",
            "unit": "per user / month",
            "valid_from": "2026-01-01",
        },
    )

    def search(q: str) -> dict:  # type: ignore[type-arg]
        r = c.post("/api/v1/knowledge/search", headers=h, json={"query": q})
        return r.json()["data"]  # type: ignore[no-any-return]

    assert search("How much does the Enterprise SSO add-on cost per user?")["status"] == "ABSTAINED"
    d = search("How much does Northstar Flow Platform cost per user?")
    assert d["status"] == "ANSWERED" and "1499.00" in d["answer"]


def test_docx_with_huge_uncompressed_size_is_rejected(api) -> None:  # type: ignore[no-untyped-def]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", b"<w:document/>")
        z.writestr("word/media/bomb.bin", b"\x00" * (120 * 1024 * 1024))
    c, h = _owner(api)
    r = upload(c, h, buf.getvalue(), filename="bomb.docx")
    assert (r.status_code, r.json()["error"]["code"]) == (422, "ARCHIVE_TOO_LARGE")


def test_parser_output_is_capped_without_buffering_it_all(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from app.modules.knowledge.extraction import ExtractionError, extract

    p = tmp_path / "big.txt"
    p.write_text("word " * 50_000)
    with pytest.raises(ExtractionError) as e:
        extract(p, "txt", max_output=10_000)
    assert e.value.code == "EXTRACTION_OUTPUT_TOO_LARGE"


def test_agent_scope_with_non_id_entries_does_not_crash_search(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    _approve(c, h, b"Every learner gets weekly one-to-one mentoring.")
    a = c.post(
        "/api/v1/agents",
        headers=h,
        json={
            "name": "R",
            "role": "qualification",
            "objective": "x",
            "knowledge_scope": ["pricing"],
        },
    ).json()["data"]
    c.put(
        f"/api/v1/agents/{a['id']}/grants",
        headers=h,
        json={"grants": [{"tool_name": "knowledge.search"}]},
    )
    c.patch(f"/api/v1/agents/{a['id']}", headers=h, json={"status": "active"})
    r = c.post(
        "/api/v1/knowledge/search",
        headers=h,
        json={"query": "Is there mentoring?", "agent_id": a["id"]},
    )
    assert r.status_code == 200 and r.json()["data"]["status"] == "ABSTAINED"
