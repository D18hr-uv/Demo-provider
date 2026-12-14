"""P11-06 security and tenant regression sweep over EVERY API route (from the OpenAPI schema),
so a route added later without an auth guard or tenant check fails here, not in a demo."""

import re
import uuid
from typing import Any

from sqlalchemy import Engine, text

from tests.demo_helpers import (
    approved_source,
    book,
    booking_link,
    demo_setup,
    open_all_week,
    published_demo,
)
from tests.meeting_helpers import soon

# Routes anyone may call. Each is guarded another way (token in path, signature, rate limits).
PUBLIC = (
    re.compile(r"^/api/v1/public/"),
    re.compile(r"^/api/v1/auth/(login|register)$"),
    re.compile(r"^/api/v1/webhooks/\{provider\}$"),
    re.compile(r"^/(health|ready)$"),
)
# Routes about the signed-in user, not a tenant: the tenant header does not apply.
USER_LEVEL = ("/api/v1/me", "/api/v1/auth/logout", "/api/v1/tenants", "/api/v1/capabilities")
PARAM = re.compile(r"\{[^}]+\}")


def _routes(client: Any) -> list[tuple[str, str]]:
    spec = client.get("/openapi.json").json()
    return [(m.upper(), p) for p, ops in sorted(spec["paths"].items()) for m in ops]


def _call(client: Any, method: str, path: str, headers: dict[str, str] | None = None) -> Any:
    kw: dict[str, Any] = {"headers": headers or {}}
    if method in ("POST", "PUT", "PATCH"):
        kw["json"] = {}
    return client.request(method, path, **kw)


def test_every_private_route_needs_a_session(api) -> None:  # type: ignore[no-untyped-def]
    anon = api()
    tenant = {"X-Tenant-ID": str(uuid.uuid4())}
    leaks = []
    for method, path in _routes(anon):
        if any(p.search(path) for p in PUBLIC) or path == "/api/v1/auth/logout":
            continue
        r = _call(anon, method, PARAM.sub(str(uuid.uuid4()), path), tenant)
        if r.status_code != 401:
            leaks.append(f"{method} {path} -> {r.status_code}")
    assert leaks == []


def _snapshot(engine: Engine, tenant_id: str) -> dict[str, str]:
    """A fingerprint of every row the tenant owns, to prove the sweep changed nothing."""
    out = {}
    with engine.connect() as conn:
        tables = conn.execute(
            text(
                "SELECT table_name FROM information_schema.columns "
                "WHERE column_name = 'tenant_id' AND table_schema = 'public'"
            )
        ).scalars()
        for t in sorted(set(tables)):
            out[t] = conn.execute(
                text(
                    f"SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) "
                    f"FROM {t} x WHERE tenant_id = :t"
                ),  # fmt: skip
                {"t": tenant_id},
            ).scalar_one()
    return out


def _tenant_ids(engine: Engine, tenant_id: str) -> list[str]:
    """One id from every tenant-scoped table that has rows for this tenant."""
    out: list[str] = [tenant_id]
    with engine.connect() as conn:
        tables = conn.execute(
            text(
                "SELECT c.table_name FROM information_schema.columns c "
                "JOIN information_schema.columns i ON i.table_name = c.table_name "
                "AND i.column_name = 'id' AND i.table_schema = 'public' "
                "WHERE c.column_name = 'tenant_id' AND c.table_schema = 'public'"
            )
        ).scalars()
        for t in sorted(set(tables)):
            row = conn.execute(
                text(f"SELECT id::text FROM {t} WHERE tenant_id = :t LIMIT 1"), {"t": tenant_id}
            ).scalar()
            if row:
                out.append(row)
    return out


def test_another_tenant_never_reaches_these_records(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = demo_setup(api)
    approved_source(a)
    demo = published_demo(a)
    open_all_week(a)
    r = a["c"].post(
        f"/api/v1/demos/{demo['id']}/sessions",
        headers=a["h"],
        json={"start_at": soon(30), "timezone": "UTC"},
    )
    assert r.status_code == 201, r.text
    book(api(), booking_link(a, demo), soon(120))
    ids = _tenant_ids(clean_db, a["tenant"]["id"])
    assert len(ids) > 15  # a rich tenant: leads, contacts, demos, sessions, bookings, sources...

    before = _snapshot(clean_db, a["tenant"]["id"])
    b = demo_setup(api, email="b@x.test")
    leaks = []
    for method, path in _routes(b["c"]):
        if any(p.search(path) for p in PUBLIC) or not PARAM.search(path):
            continue
        for rid in ids:
            r = _call(b["c"], method, PARAM.sub(rid, path), b["h"])
            # A scoped lookup may answer 200 with an empty default; it must not carry A's data.
            if 200 <= r.status_code < 300 and any(i in r.text for i in ids):
                leaks.append(f"{method} {path} with A's {rid} -> {r.status_code}")
    assert leaks == []
    after = _snapshot(clean_db, a["tenant"]["id"])
    assert [t for t in before if before[t] != after[t]] == []  # nothing of A's was changed


def test_a_non_member_cannot_use_another_tenants_header(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = demo_setup(api)
    b = demo_setup(api, email="b@x.test")
    leaks = []
    for method, path in _routes(b["c"]):
        if any(p.search(path) for p in PUBLIC) or path in USER_LEVEL:
            continue
        r = _call(b["c"], method, PARAM.sub(str(uuid.uuid4()), path), a["h"])
        if 200 <= r.status_code < 300:
            leaks.append(f"{method} {path} -> {r.status_code}")
    assert leaks == []
