"""The request's DB transaction must commit BEFORE the response is sent."""

import uuid

import pytest
from sqlalchemy.orm import Session as OrmSession

from app.core.errors import AppError
from app.modules.businesses import service as business_service
from app.modules.identity import service as identity_service


def test_commit_failure_is_reported_not_hidden(api, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    def broken_commit(self: OrmSession) -> None:
        raise RuntimeError("database went away during commit")

    monkeypatch.setattr(OrmSession, "commit", broken_commit)
    r = api().post(
        "/api/v1/auth/register",
        json={"email": "c@x.test", "password": "correct-horse-1", "display_name": "C"},
    )
    assert r.status_code == 500
    assert r.json()["error"]["code"] == "INTERNAL_ERROR"


def test_errors_are_fresh_instances_per_raise(api) -> None:  # type: ignore[no-untyped-def]
    c = api()
    db = OrmSession(bind=c.app.state.engine)
    caught: list[AppError] = []
    for _ in range(2):
        try:
            business_service.get_business(db, uuid.uuid4(), uuid.uuid4())
        except AppError as exc:
            caught.append(exc)
        try:
            identity_service.login(db, "ghost@x.test", "whatever-1")
        except AppError as exc:
            caught.append(exc)
    db.close()
    assert len(caught) == 4
    assert len({id(e) for e in caught}) == 4
    assert {e.code for e in caught} == {"NOT_FOUND", "INVALID_CREDENTIALS"}
