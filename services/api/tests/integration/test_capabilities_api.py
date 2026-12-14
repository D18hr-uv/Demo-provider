"""P11-07 GET /capabilities: the truth matrix plus which local services are reachable now."""

from tests.orchestration_helpers import setup


def test_capabilities_endpoint(api) -> None:  # type: ignore[no-untyped-def]
    s = setup(api)
    r = s["c"].get("/api/v1/capabilities", headers=s["h"])
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert len(d["capabilities"]) == 28
    first = d["capabilities"][0]
    assert set(first) >= {"id", "name", "status", "evidence", "limitation", "production_target"}
    env = d["environment"]
    assert set(env) == {"api", "database", "mailpit", "livekit", "sample_product"}
    assert env["api"] == "up" and env["database"] == "up"
    assert all(v in ("up", "down") for v in env.values())


def test_capabilities_need_a_session(api) -> None:  # type: ignore[no-untyped-def]
    assert api().get("/api/v1/capabilities").status_code == 401
