"""P6 review fixes (self-review): lock ordering and run-state edge cases."""

import threading
import time
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.orchestration import approvals, runner, tasks, worker
from app.modules.orchestration.models import AgentRun, ApprovalRequest
from tests.orchestration_helpers import agent, run, setup, start


@pytest.fixture(autouse=True)
def _no_worker(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.modules.orchestration import routes

    monkeypatch.setattr(routes, "kick_worker", lambda request, background: None)


def test_expiry_sweep_locks_run_before_approval(api, clean_db: Engine) -> None:  # type: ignore[no-untyped-def]
    """Every path locks the run row, then the approval. A sweep that did it the other way round
    deadlocked against an approver acting on the same run at expiry time."""
    s = setup(api)
    run_id = uuid.UUID(start(s, agent(s, "outreach")).json()["data"]["id"])
    runner.advance(clean_db, run_id)
    assert run(s, str(run_id))["status"] == "waiting_approval"
    later = tasks.utcnow() + approvals.APPROVAL_TTL + timedelta(minutes=1)
    holding = threading.Event()
    errors: list[BaseException] = []

    def approver_like() -> None:
        try:
            with Session(clean_db) as db, db.begin():
                db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
                holding.set()
                time.sleep(0.6)  # the sweep starts meanwhile
                db.scalar(
                    select(ApprovalRequest)
                    .where(ApprovalRequest.run_id == run_id)
                    .with_for_update()
                )
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    def sweeper() -> None:
        try:
            holding.wait()
            worker.expire_approvals(clean_db, later)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=approver_like), threading.Thread(target=sweeper)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    with Session(clean_db) as db:
        assert db.scalar(select(ApprovalRequest.status)) == "expired"
