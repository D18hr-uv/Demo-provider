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


# --- P11 review: list routes, query filters and writes that actually reach their handlers ---


def _resolve(spec: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in s:
        s = spec["components"]["schemas"][s["$ref"].rsplit("/", 1)[1]]
    for key in ("anyOf", "oneOf"):
        if key in s:  # Optional[X] → X
            options = [o for o in s[key] if o.get("type") != "null"]
            return _resolve(spec, options[0]) if options else {"type": "null"}
    if "allOf" in s:
        return _resolve(spec, s["allOf"][0])
    return s


def _id_for(name: str, by_table: dict[str, str], tenant: str) -> str:
    if name.endswith("_no"):
        return "1"
    stem = name.removesuffix("_ids").removesuffix("_id").removesuffix("Id")
    for t, rid in by_table.items():
        if t in (stem + "s", stem + "es") or t.endswith("_" + stem + "s"):
            return rid
    return tenant


def _value(
    spec: dict[str, Any], name: str, s: dict[str, Any], ids: dict[str, str], tenant: str
) -> Any:
    s = _resolve(spec, s)
    if "enum" in s:
        return s["enum"][0]
    if "default" in s and s["default"] is not None:
        return s["default"]
    t = s.get("type")
    if t == "string":
        if s.get("format") == "uuid" or name.endswith("_id") or name == "id":
            return _id_for(name, ids, tenant)
        if s.get("format") == "date-time":
            return soon(60)
        if s.get("format") == "date":
            return soon(60)[:10]
        if s.get("format") == "email" or "email" in name:
            return "sweep@example.test"
        known = {"timezone": "UTC", "country": "IN", "currency": "INR", "stage_code": "qualified"}
        return known.get(name, "sweep value " + "x" * int(s.get("minLength", 0)))
    if t in ("integer", "number"):
        return max(s.get("minimum", 1), 1)
    if t == "boolean":
        return False
    if t == "array":
        item = s.get("items", {})
        return (
            [_value(spec, name.removesuffix("s"), item, ids, tenant)] if s.get("minItems") else []
        )
    if t == "object" or "properties" in s:
        return {
            k: _value(spec, k, v, ids, tenant)
            for k, v in s.get("properties", {}).items()
            if k in s.get("required", [])
        }
    return None


def _ids_by_table(engine: Engine, tenant_id: str) -> dict[str, str]:
    out: dict[str, str] = {}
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
                out[t] = row
    return out


def test_another_tenant_never_lists_or_writes_these_records(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    a = demo_setup(api)
    approved_source(a)
    demo = published_demo(a)
    open_all_week(a)
    book(api(), booking_link(a, demo), soon(120))
    by_table = _ids_by_table(clean_db, a["tenant"]["id"])
    ids = [a["tenant"]["id"], *by_table.values()]
    before = _snapshot(clean_db, a["tenant"]["id"])

    b = demo_setup(api, email="b@x.test")
    spec = b["c"].get("/openapi.json").json()
    leaks, reached, total = [], 0, 0
    for path, ops in sorted(spec["paths"].items()):
        if any(p.search(path) for p in PUBLIC) or path in USER_LEVEL:
            continue
        for method, op in ops.items():
            method = method.upper()
            url = PARAM.sub(lambda m: _id_for(m.group(0)[1:-1], by_table, a["tenant"]["id"]), path)
            query = {
                q["name"]: _id_for(q["name"], by_table, a["tenant"]["id"])
                for q in op.get("parameters", [])
                if q.get("in") == "query" and q["name"].endswith("_id")
            }
            body = None
            content = op.get("requestBody", {}).get("content", {})
            if "application/json" in content:
                body = _value(
                    spec, "", content["application/json"]["schema"], by_table, a["tenant"]["id"]
                )
            calls: list[tuple[dict[str, str], Any]] = [({}, body)]
            if query:
                calls.append((query, body))
            if isinstance(
                body, dict
            ):  # also each optional field on its own, so updates change something
                schema = _resolve(spec, content["application/json"]["schema"])
                for k, v in schema.get("properties", {}).items():
                    if k not in body:
                        calls.append(
                            ({}, {**body, k: _value(spec, k, v, by_table, a["tenant"]["id"])})
                        )
            for n, (params, payload) in enumerate(calls):
                kw: dict[str, Any] = {"headers": b["h"], "params": params}
                if payload is not None:
                    kw["json"] = payload
                elif method in ("POST", "PUT", "PATCH") and "multipart/form-data" not in content:
                    kw["json"] = {}
                r = b["c"].request(method, url, **kw)
                if n == 0:  # the base call of each route: did it get past request validation?
                    total += 1
                    reached += "VALIDATION_ERROR" not in r.text
                if 200 <= r.status_code < 300 and any(i in r.text for i in ids):
                    leaks.append(f"{method} {path} {params or ''} -> {r.status_code}")
    assert leaks == []
    after = _snapshot(clean_db, a["tenant"]["id"])
    assert [t for t in before if before[t] != after[t]] == []  # nothing of A's was changed
    assert reached >= 0.9 * total, (reached, total)  # calls reach handlers, not just validation
