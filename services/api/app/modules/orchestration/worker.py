"""Worker (P6-08, P7, P8): claim leased tasks — advance agent runs, dispatch outbound messages,
move demo sessions through their lifecycle and send booking emails —
retry with backoff, recover crashes.

Run: ``make worker`` (loops; also processes queued knowledge jobs). The API additionally kicks
``run_pending`` after each request that queues work, so the demo works without the loop; the
loop is what recovers work whose worker died.
"""

import logging
import signal
import time
import uuid
from datetime import datetime
from types import FrameType

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app.modules.conversations import dispatcher
from app.modules.conversations.suppression import SEND_TASK
from app.modules.demos import emails as demo_emails
from app.modules.demos import scheduler as demo_scheduler
from app.modules.orchestration import runner, tasks
from app.modules.orchestration.models import TERMINAL, AgentRun, ApprovalRequest
from app.modules.orchestration.service import RUN_TASK, add_step

log = logging.getLogger(__name__)
POLL_SECONDS = 2.0


def expire_approvals(engine: Engine, now: datetime) -> int:
    """Pending approvals past their expiry become expired; their runs are re-queued to move on.

    Lock order is run, then approval — the same as approve/reject/revise/cancel and the runner —
    so the sweep cannot deadlock with a person acting on the same run.
    """
    with Session(engine) as db:
        due = db.execute(
            select(ApprovalRequest.id, ApprovalRequest.run_id).where(
                ApprovalRequest.status == "pending", ApprovalRequest.expires_at <= now
            )
        ).all()
    expired = 0
    for approval_id, run_id in due:
        with Session(engine) as db, db.begin():
            run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
            a = db.scalar(
                select(ApprovalRequest).where(ApprovalRequest.id == approval_id).with_for_update()
            )
            if run is None or a is None or a.status != "pending" or a.expires_at > now:
                continue  # decided meanwhile
            a.status = "expired"
            expired += 1
            if run.status == "waiting_approval":
                run.status = "queued"
                tasks.enqueue(db, run.tenant_id, RUN_TASK, run.id, run_after=now)
    return expired


def _fail_run(engine: Engine, run_id: uuid.UUID, code: str, now: datetime) -> None:
    with Session(engine) as db, db.begin():
        run = db.scalar(select(AgentRun).where(AgentRun.id == run_id).with_for_update())
        if run is None or run.status in TERMINAL:
            return
        run.status, run.ended_at, run.error_code = "failed", now, code
        add_step(db, run, "failed", f"Run failed: {code}.", data={"error_code": code})


def run_pending(engine: Engine, now: datetime | None = None, limit: int = 10) -> int:
    """One worker pass. Returns how many tasks were processed."""
    now = now or tasks.utcnow()
    expire_approvals(engine, now)
    demo_scheduler.tick(engine, now)
    result = tasks.claim(engine, now, limit)
    for gone in result.gave_up:
        if gone.kind == RUN_TASK:
            _fail_run(engine, gone.ref_id, "WORKER_GAVE_UP", now)
        if gone.kind == SEND_TASK:
            dispatcher.fail_message(engine, gone.ref_id, "SEND_FAILED")
        if gone.kind == demo_emails.EMAIL_TASK:
            demo_emails.fail(engine, gone.ref_id)
    for task in result.claimed:
        try:
            if task.kind == RUN_TASK:
                runner.advance(engine, task.ref_id)
            if task.kind == SEND_TASK:
                dispatcher.dispatch(engine, task.ref_id)
            if task.kind == demo_emails.EMAIL_TASK:
                demo_emails.dispatch(engine, task.ref_id)
            tasks.complete(engine, task.id, now)
        except Exception as exc:  # noqa: BLE001 — any failure is retried, then recorded
            log.warning("task %s failed: %s", task.id, exc)
            if tasks.fail_or_retry(engine, task.id, type(exc).__name__, now) == "failed":
                if task.kind == RUN_TASK:
                    _fail_run(engine, task.ref_id, "WORKER_FAILED", now)
                if task.kind == SEND_TASK:
                    dispatcher.fail_message(engine, task.ref_id, "SEND_FAILED")
                if task.kind == demo_emails.EMAIL_TASK:
                    demo_emails.fail(engine, task.ref_id)
    return len(result.claimed)


def main() -> None:  # pragma: no cover - process loop
    from app.core.config import get_settings
    from app.db.session import get_engine
    from app.modules.conversations import chat
    from app.modules.knowledge import worker as knowledge_worker
    from app.modules.knowledge.storage import ObjectStore

    settings = get_settings()
    engine = get_engine(settings)
    store = ObjectStore(settings.storage_dir)
    stopping = {"now": False}

    def stop(signum: int, frame: FrameType | None) -> None:
        stopping["now"] = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    print(
        "worker: agent runs, outbound messages, demo sessions and emails, knowledge jobs, chat "
        "retention (Ctrl+C stops)"
    )
    while not stopping["now"]:
        knowledge_worker.run_pending(engine, store)
        chat.purge_chat(engine)
        if run_pending(engine) == 0:
            time.sleep(POLL_SECONDS)
    engine.dispose()
    print("worker: stopped")


if __name__ == "__main__":
    main()
