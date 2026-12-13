"""The AI host worker process: ``python -m app.modules.meeting.host_worker`` (``make dev-host``).

Every couple of seconds it claims due demo sessions (exactly once, see ``host.claim_due``) and runs
an AI host for each. If the room cannot be reached after bounded retries the session switches to
the static presentation and nothing claims the host joined (spec "Failure behaviour")."""

import asyncio
import logging
import os
import signal
import socket
import uuid
from collections.abc import Callable, Sequence
from datetime import UTC, datetime

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.meeting import host
from app.modules.meeting.browser import BrowserLike
from app.modules.meeting.transport import RoomClient

log = logging.getLogger("aisw.host")
RETRY_DELAYS = (2.0, 4.0, 8.0)


async def run_session(
    engine: Engine,
    session_id: uuid.UUID,
    worker_id: str,
    room_factory: Callable[[], RoomClient],
    retry_delays: Sequence[float] = RETRY_DELAYS,
    tick_seconds: float = 1.0,
    max_ticks: int | None = None,
    step_seconds: int | None = None,
    browser_factory: host.BrowserFactory | None = None,
) -> None:
    room = room_factory()
    eng = host.HostEngine(
        engine,
        session_id,
        room,
        worker_id,
        step_seconds=step_seconds or get_settings().host_step_seconds,
        browser_factory=browser_factory,
    )
    last: Exception | None = None
    for delay in (0.0, *retry_delays):
        await asyncio.sleep(delay)
        with Session(engine) as db, db.begin():
            # Renew the lease before each attempt so no other worker takes over mid-retry.
            if not host.heartbeat(db, session_id, worker_id, datetime.now(UTC)):
                await _quietly_disconnect(room)
                return
        try:
            await eng.start()
            last = None
            break
        except host.LostLease:
            await _quietly_disconnect(room)
            return
        except Exception as exc:  # noqa: BLE001 — any connect failure counts as a retry
            last = exc
            log.warning("host could not join %s: %s", session_id, exc)
    if last is not None:
        with Session(engine) as db, db.begin():
            host.mark_fallback(db, session_id, worker_id, str(last))
        await _quietly_disconnect(room)
        return
    ticks = 0
    try:
        while max_ticks is None or ticks < max_ticks:
            ticks += 1
            if not await eng.tick():
                return
            await asyncio.sleep(tick_seconds)
    except BaseException:
        # Shutdown or a crash: hand the session back so another worker can host it at once.
        with Session(engine) as db, db.begin():
            host.release(db, session_id, worker_id)
        raise
    finally:
        await eng.close_browser()  # never leave a demo browser running
        await _quietly_disconnect(room)


def real_browser(
    domains: list[str], origins: list[str], on_blocked: Callable[[str, str], None]
) -> BrowserLike:
    from app.modules.meeting.browser import BrowserSession

    return BrowserSession(
        domains, origins, on_blocked, timeout_ms=get_settings().browser_action_timeout_ms
    )


async def _quietly_disconnect(room: RoomClient) -> None:
    try:
        await room.disconnect()
    except Exception:  # noqa: BLE001 — leaving a room that is already gone
        pass


async def poll_once(
    engine: Engine,
    worker_id: str,
    room_factory: Callable[[], RoomClient],
    running: dict[uuid.UUID, asyncio.Task[None]] | None = None,
    max_ticks: int | None = None,
) -> int:
    """Claim due sessions and start a host for each. In tests (no ``running``) runs them to the
    end of ``max_ticks``. Returns how many sessions were claimed."""
    with Session(engine) as db, db.begin():
        claimed = host.claim_due(db, worker_id, datetime.now(UTC))
    if running is None:
        for sid in claimed:
            await run_session(engine, sid, worker_id, room_factory, max_ticks=max_ticks)
        return len(claimed)
    for sid in [k for k, t in running.items() if t.done()]:
        del running[sid]
    for sid in claimed:
        if sid not in running:
            running[sid] = asyncio.create_task(
                run_session(engine, sid, worker_id, room_factory, browser_factory=real_browser)
            )
    return len(claimed)


async def main() -> None:
    from app.modules.meeting.livekit_room import LiveKitRoom

    logging.basicConfig(level=logging.INFO, format="%(asctime)s host %(message)s")
    engine = create_engine(get_settings().database_url, pool_pre_ping=True)
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    running: dict[uuid.UUID, asyncio.Task[None]] = {}
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    log.info("AI host worker %s started", worker_id)
    while not stop.is_set():
        try:
            n = await poll_once(engine, worker_id, LiveKitRoom, running)
            if n:
                log.info("joined %d demo room(s)", n)
        except Exception:  # noqa: BLE001 — keep the worker alive; the next poll retries
            log.exception("poll failed")
        try:
            await asyncio.wait_for(stop.wait(), 2.0)
        except TimeoutError:
            pass
    for task in running.values():
        task.cancel()
    await asyncio.gather(*running.values(), return_exceptions=True)
    engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
