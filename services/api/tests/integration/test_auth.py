"""FR-IAM-001/003: prototype-only local authentication with revocable sessions."""

from sqlalchemy import Engine, text

from tests.conftest import register


def test_register_sets_httponly_cookie_and_me_works(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    r = c.post(
        "/api/v1/auth/register",
        json={"email": " New@Example.TEST ", "password": "correct-horse-1", "display_name": "N"},
    )
    assert r.status_code == 201
    assert r.json()["data"]["user"]["email"] == "new@example.test"
    cookie = r.headers["set-cookie"]
    assert "aisw_session=" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    me = c.get("/api/v1/me")
    assert me.status_code == 200
    assert me.json()["data"] == {
        "user": r.json()["data"]["user"],
        "memberships": [],
    }


def test_duplicate_email_case_insensitive(api) -> None:  # type: ignore[no-untyped-def]
    register(api(), "a@x.test")
    r = api().post(
        "/api/v1/auth/register",
        json={"email": "A@X.test", "password": "correct-horse-1", "display_name": "A"},
    )
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "EMAIL_TAKEN"


def test_short_password_rejected(api) -> None:  # type: ignore[no-untyped-def]
    r = api().post(
        "/api/v1/auth/register",
        json={"email": "s@x.test", "password": "short", "display_name": "S"},
    )
    assert r.status_code == 422
    assert {d["field"] for d in r.json()["error"]["details"]} == {"password"}


def test_login_failures_are_indistinguishable(api) -> None:  # type: ignore[no-untyped-def]
    register(api(), "l@x.test")
    wrong = api().post("/api/v1/auth/login", json={"email": "l@x.test", "password": "nope-nope-1"})
    unknown = api().post(
        "/api/v1/auth/login", json={"email": "ghost@x.test", "password": "nope-nope-1"}
    )
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"] == unknown.json()["error"]
    assert wrong.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_then_me(api) -> None:  # type: ignore[no-untyped-def]
    register(api(), "m@x.test")
    c = api()
    r = c.post("/api/v1/auth/login", json={"email": "M@x.test", "password": "correct-horse-1"})
    assert r.status_code == 200
    assert c.get("/api/v1/me").status_code == 200


def test_logout_revokes_session(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c, "o@x.test")
    token = c.cookies.get("aisw_session")
    assert c.post("/api/v1/auth/logout").status_code == 200
    thief = api()
    thief.cookies.set("aisw_session", token)
    assert thief.get("/api/v1/me").status_code == 401
    assert c.post("/api/v1/auth/logout").status_code == 200  # idempotent


def test_expired_session_rejected(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c, "e@x.test")
    with clean_db.begin() as conn:
        conn.execute(text("UPDATE sessions SET expires_at = now() - interval '1 minute'"))
    r = c.get("/api/v1/me")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


def test_me_without_cookie(api) -> None:  # type: ignore[no-untyped-def]
    assert api().get("/api/v1/me").status_code == 401


def test_secrets_not_stored_in_plaintext(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    c = api()
    register(c, "p@x.test", "correct-horse-1")
    token = c.cookies.get("aisw_session")
    with clean_db.connect() as conn:
        pw = conn.execute(text("SELECT password_hash FROM users")).scalar_one()
        hashes = conn.execute(text("SELECT token_hash FROM sessions")).scalars().all()
    assert pw.startswith("$argon2id$")
    assert token not in hashes and len(hashes) == 1
