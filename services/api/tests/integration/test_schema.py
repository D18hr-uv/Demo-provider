"""P1-01: identity, tenancy and business schema invariants."""

import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError


def _user(conn, email: str) -> uuid.UUID:  # type: ignore[no-untyped-def]
    return conn.execute(
        text(
            "INSERT INTO users (email_norm, display_name, password_hash) "
            "VALUES (:e, 'U', 'x') RETURNING id"
        ),
        {"e": email},
    ).scalar_one()


def _tenant(conn, name: str) -> uuid.UUID:  # type: ignore[no-untyped-def]
    return conn.execute(
        text("INSERT INTO tenants (name) VALUES (:n) RETURNING id"), {"n": name}
    ).scalar_one()


def _workspace(conn, tenant_id: uuid.UUID) -> uuid.UUID:  # type: ignore[no-untyped-def]
    return conn.execute(
        text("INSERT INTO workspaces (tenant_id, name) VALUES (:t, 'Main') RETURNING id"),
        {"t": tenant_id},
    ).scalar_one()


def test_membership_unique_per_tenant_user(clean_db: Engine) -> None:
    with clean_db.begin() as conn:
        u, t = _user(conn, "a@x.test"), _tenant(conn, "A")
        conn.execute(
            text("INSERT INTO memberships (tenant_id, user_id, role) VALUES (:t, :u, 'owner')"),
            {"t": t, "u": u},
        )
    with pytest.raises(IntegrityError), clean_db.begin() as conn:
        conn.execute(
            text("INSERT INTO memberships (tenant_id, user_id, role) VALUES (:t, :u, 'admin')"),
            {"t": t, "u": u},
        )


def test_role_check_constraint(clean_db: Engine) -> None:
    with pytest.raises(IntegrityError), clean_db.begin() as conn:
        u, t = _user(conn, "b@x.test"), _tenant(conn, "B")
        conn.execute(
            text("INSERT INTO memberships (tenant_id, user_id, role) VALUES (:t, :u, 'god')"),
            {"t": t, "u": u},
        )


def test_business_cannot_reference_other_tenants_workspace(clean_db: Engine) -> None:
    with clean_db.begin() as conn:
        ta, tb = _tenant(conn, "A"), _tenant(conn, "B")
        wb = _workspace(conn, tb)
    with pytest.raises(IntegrityError), clean_db.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO business_profiles "
                "(tenant_id, workspace_id, display_name, industry, country, timezone, language) "
                "VALUES (:ta, :wb, 'Biz', 'SaaS', 'IN', 'Asia/Kolkata', 'en')"
            ),
            {"ta": ta, "wb": wb},
        )


def test_email_norm_unique(clean_db: Engine) -> None:
    with clean_db.begin() as conn:
        _user(conn, "c@x.test")
    with pytest.raises(IntegrityError), clean_db.begin() as conn:
        _user(conn, "c@x.test")
