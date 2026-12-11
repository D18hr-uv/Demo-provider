"""P3-08 / FR-KNOW-009: new versions, reprocess and deletion propagate to retrieval."""

from sqlalchemy import Engine, text

from tests.conftest import add_member, create_tenant, register, upload

V1 = b"Every learner gets weekly one-to-one mentoring sessions with an analyst."
V2 = b"The course now offers live evening classes on weekdays only."
Q_OLD = "Do learners get one-to-one mentoring?"
Q_NEW = "Are there live evening classes?"


def _owner(api, email: str = "o@x.test"):  # type: ignore[no-untyped-def]
    c = api()
    register(c, email)
    return c, {"X-Tenant-ID": create_tenant(c, f"T {email}")["id"]}


def _active(c, h, content: bytes = V1):  # type: ignore[no-untyped-def]
    s = upload(c, h, content).json()["data"]
    assert c.post(f"/api/v1/knowledge/sources/{s['id']}/approve", headers=h).status_code == 200
    return s


def _status(c, h, q: str) -> str:  # type: ignore[no-untyped-def]
    return c.post("/api/v1/knowledge/search", headers=h, json={"query": q}).json()["data"]["status"]


def _new_version(c, h, sid: str, content: bytes, name: str = "v2.txt"):  # type: ignore[no-untyped-def]
    return c.post(
        f"/api/v1/knowledge/sources/{sid}/versions",
        headers=h,
        files={"file": (name, content, "text/plain")},
    )


def _chunks(engine: Engine, sid: str) -> list[int]:
    with engine.connect() as conn:
        return (
            conn.execute(
                text("SELECT source_version FROM knowledge_chunks WHERE source_id = :s"), {"s": sid}
            )
            .scalars()
            .all()
        )


def test_new_version_replaces_old_content_after_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    s = _active(c, h)
    r = _new_version(c, h, s["id"], V2)
    assert r.status_code == 202, r.text
    got = c.get(f"/api/v1/knowledge/sources/{s['id']}", headers=h).json()["data"]
    assert (got["version"], got["status"], got["approved_version"]) == (2, "ready", 1)
    assert set(_chunks(clean_db, s["id"])) == {2}
    assert _status(c, h, Q_OLD) == "ABSTAINED"  # stale v1 never served once v2 is indexed
    assert _status(c, h, Q_NEW) == "ABSTAINED"  # v2 not approved yet
    c.post(f"/api/v1/knowledge/sources/{s['id']}/approve", headers=h)
    d = c.post("/api/v1/knowledge/search", headers=h, json={"query": Q_NEW}).json()["data"]
    assert d["status"] == "ANSWERED" and d["evidence"][0]["version"] == 2


def test_old_version_keeps_serving_while_new_version_processes(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    from app.modules.knowledge.worker import run_pending

    c, h = _owner(api)
    s = _active(c, h)
    c.app.state.run_knowledge_job = None
    _new_version(c, h, s["id"], V2)
    assert (
        c.get(f"/api/v1/knowledge/sources/{s['id']}", headers=h).json()["data"]["status"]
        == "processing"
    )
    assert _status(c, h, Q_OLD) == "ANSWERED"
    run_pending(clean_db, c.app.state.object_store)
    assert _status(c, h, Q_OLD) == "ABSTAINED"


def test_reprocess_keeps_active_source_active(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    s = _active(c, h)
    r = c.post(f"/api/v1/knowledge/sources/{s['id']}/reprocess", headers=h)
    assert r.status_code == 202
    got = c.get(f"/api/v1/knowledge/sources/{s['id']}", headers=h).json()["data"]
    assert (got["status"], got["version"], got["chunk_count"]) == ("active", 1, 1)
    assert (got["job"]["kind"], got["job"]["status"]) == ("reprocess", "SUCCEEDED")
    assert _status(c, h, Q_OLD) == "ANSWERED"


def test_delete_propagates_to_chunks_objects_and_search(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    s = _active(c, h)
    obj = c.app.state.settings.storage_dir / "objects" / h["X-Tenant-ID"] / s["checksum"]
    assert obj.exists()
    r = c.delete(f"/api/v1/knowledge/sources/{s['id']}", headers=h)
    assert r.status_code == 200 and r.json()["data"]["status"] == "deleted"
    assert _chunks(clean_db, s["id"]) == []
    assert not obj.exists()
    assert _status(c, h, Q_OLD) == "ABSTAINED"
    assert c.delete(f"/api/v1/knowledge/sources/{s['id']}", headers=h).status_code == 200
    for path in ("approve", "reprocess"):
        r = c.post(f"/api/v1/knowledge/sources/{s['id']}/{path}", headers=h)
        assert (r.status_code, r.json()["error"]["code"]) == (409, "SOURCE_DELETED")
    r = _new_version(c, h, s["id"], V2)
    assert (r.status_code, r.json()["error"]["code"]) == (409, "SOURCE_DELETED")


def test_delete_keeps_object_shared_with_live_source(api) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    a = _active(c, h)
    b = _active(c, h)  # same bytes → same object
    c.delete(f"/api/v1/knowledge/sources/{a['id']}", headers=h)
    obj = c.app.state.settings.storage_dir / "objects" / h["X-Tenant-ID"] / b["checksum"]
    assert obj.exists()
    assert _status(c, h, Q_OLD) == "ANSWERED"


def test_lifecycle_permissions_and_isolation(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c, h = _owner(api)
    s = _active(c, h)
    v = api()
    u = register(v, "v@x.test")
    add_member(clean_db, h["X-Tenant-ID"], u["id"], "analyst")
    assert v.delete(f"/api/v1/knowledge/sources/{s['id']}", headers=h).status_code == 403
    assert v.post(f"/api/v1/knowledge/sources/{s['id']}/reprocess", headers=h).status_code == 403
    other, ho = _owner(api, "z@x.test")
    assert other.delete(f"/api/v1/knowledge/sources/{s['id']}", headers=ho).status_code == 404
    assert _new_version(other, ho, s["id"], V2).status_code == 404
    assert _new_version(c, h, s["id"], b"MZ\x90binary").status_code == 422
