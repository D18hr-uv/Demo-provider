"""P0-07: correlation ID on every response; standard response/error envelopes."""

import uuid

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.envelope import ok
from app.core.errors import AppError
from app.main import create_app

URL = "postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_test"


class Item(BaseModel):
    name: str


@pytest.fixture
def app() -> FastAPI:
    app = create_app(Settings(app_env="test", database_url=URL, _env_file=None))

    @app.get("/_t/ok")
    def _ok() -> dict[str, object]:
        return ok({"hello": "world"})

    @app.get("/_t/denied")
    def _denied() -> None:
        raise AppError("POLICY_DENIED", "This action is not permitted.", 403)

    @app.get("/_t/boom")
    def _boom() -> None:
        raise RuntimeError("secret-internal-detail")

    @app.post("/_t/items")
    def _items(item: Item) -> dict[str, object]:
        return ok(item.model_dump())

    return app


@pytest.fixture
def client(app: FastAPI) -> TestClient:
    return TestClient(app, raise_server_exceptions=False)


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


def test_generates_request_id(client: TestClient) -> None:
    r = client.get("/_t/ok")
    rid = r.headers["X-Request-ID"]
    assert _is_uuid(rid)
    assert r.json() == {"data": {"hello": "world"}, "meta": {"request_id": rid}}


def test_echoes_valid_inbound_request_id(client: TestClient) -> None:
    inbound = str(uuid.uuid4())
    r = client.get("/_t/ok", headers={"X-Request-ID": inbound})
    assert r.headers["X-Request-ID"] == inbound
    assert r.json()["meta"]["request_id"] == inbound


@pytest.mark.parametrize("bad", ["not-a-uuid", "x" * 5000])
def test_replaces_invalid_inbound_request_id(client: TestClient, bad: str) -> None:
    r = client.get("/_t/ok", headers={"X-Request-ID": bad})
    rid = r.headers["X-Request-ID"]
    assert rid != bad and _is_uuid(rid)


def test_app_error_envelope(client: TestClient) -> None:
    r = client.get("/_t/denied")
    assert r.status_code == 403
    body = r.json()
    assert body["error"] == {
        "code": "POLICY_DENIED",
        "message": "This action is not permitted.",
        "details": [],
    }
    assert body["meta"]["request_id"] == r.headers["X-Request-ID"]


def test_unhandled_exception_is_500_envelope(client: TestClient) -> None:
    r = client.get("/_t/boom")
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "INTERNAL_ERROR"
    assert "secret-internal-detail" not in r.text
    assert _is_uuid(r.json()["meta"]["request_id"])
    assert r.headers["X-Request-ID"] == r.json()["meta"]["request_id"]


def test_validation_error_envelope(client: TestClient) -> None:
    r = client.post("/_t/items", json={})
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert err["details"] and all("field" in d for d in err["details"])


def test_unknown_route_404_envelope(client: TestClient) -> None:
    r = client.get("/_t/nope")
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "NOT_FOUND"


def test_unhandled_exception_keeps_inbound_request_id(client: TestClient) -> None:
    inbound = str(uuid.uuid4())
    r = client.get("/_t/boom", headers={"X-Request-ID": inbound})
    assert r.status_code == 500
    assert r.headers["X-Request-ID"] == inbound
    assert r.json()["meta"]["request_id"] == inbound


def test_unhandled_exception_has_cors_headers(client: TestClient) -> None:
    r = client.get("/_t/boom", headers={"Origin": "http://localhost:3000"})
    assert r.status_code == 500
    assert r.headers.get("access-control-allow-origin") == "http://localhost:3000"


def test_unhandled_exception_is_logged_with_request_id(
    client: TestClient, capfd: pytest.CaptureFixture[str]
) -> None:
    import json

    inbound = str(uuid.uuid4())
    capfd.readouterr()
    client.get("/_t/boom", headers={"X-Request-ID": inbound})
    lines = [
        json.loads(line) for line in capfd.readouterr().out.splitlines() if line.startswith("{")
    ]
    events = {e["event"]: e for e in lines}
    assert events["request.unhandled_exception"]["request_id"] == inbound
    assert events["request.completed"]["request_id"] == inbound
    assert events["request.completed"]["status"] == 500
