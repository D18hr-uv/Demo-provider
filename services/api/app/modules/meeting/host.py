"""P9-04/05/07 the AI demo host.

Exactly once: a worker claims a due session with one conditional UPDATE (and a 30-second
heartbeat lease, so a crashed worker's session can be re-claimed but never doubled).

Every message the host sends goes through ``_say``, which locks the session row, re-checks that
the AI may act (session open, AI in control, no emergency stop) and publishes while holding the
lock. A takeover that commits first therefore stops the message; one that arrives during the
publish waits for it. Steps, questions and answers are recorded as session events for the report.
"""

import asyncio
import logging
import uuid
from collections import deque
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import TypeAdapter
from sqlalchemy import Engine, and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.demos import invites, lifecycle, sessions
from app.modules.demos.models import (
    DemoConfig,
    DemoEvent,
    DemoParticipant,
    DemoSession,
    DemoShot,
)
from app.modules.demos.preview import answer_from_sources
from app.modules.demos.schemas import Action, ClickAction, FillAction, InspectAction, OpenAction
from app.modules.knowledge.storage import ObjectStore
from app.modules.meeting import adapter as adapter_mod
from app.modules.meeting.browser import BrowserLike
from app.modules.meeting.control import ai_may_act
from app.modules.meeting.rooms import OPEN, room_name
from app.modules.meeting.transport import RoomClient
from app.modules.usage import service as usage

BrowserFactory = Callable[[list[str], list[str], Callable[[str, str], None]], BrowserLike]

log = logging.getLogger("aisw.host")

LEASE = timedelta(seconds=30)
MAX_QUESTION = 500
MAX_QUEUE = 20
HOST_IDENTITY = "ai-host"
PUBLISH_TIMEOUT = 3.0  # seconds a message may take while the session row is locked
QUESTION_GAP = timedelta(seconds=5)  # one question per guest per 5 s
ANSWERS_PER_TICK = 3


class LostLease(Exception):
    """Another worker owns this session now: stop without touching it."""


class _PublishTimeout(Exception):
    pass


def claim_due(db: Session, worker_id: str, now: datetime) -> list[uuid.UUID]:
    """Claim open sessions that have no live host. Exactly one worker wins each row."""
    rows = db.execute(
        update(DemoSession)
        .where(
            DemoSession.status.in_(OPEN),
            DemoSession.end_at > now,
            or_(
                DemoSession.host_state == "none",
                and_(
                    DemoSession.host_state.in_(("claimed", "connected")),
                    or_(
                        DemoSession.host_heartbeat_at.is_(None),
                        DemoSession.host_heartbeat_at < now - LEASE,
                    ),
                ),
            ),
        )
        .values(host_state="claimed", host_worker_id=worker_id, host_heartbeat_at=now)
        .returning(DemoSession.id)
        .execution_options(synchronize_session=False)
    )
    return [r[0] for r in rows]


def heartbeat(db: Session, session_id: uuid.UUID, worker_id: str, now: datetime) -> bool:
    """Renew our lease. False means another worker has taken the session: stop."""
    got = db.execute(
        update(DemoSession)
        .where(
            DemoSession.id == session_id,
            DemoSession.host_worker_id == worker_id,
            DemoSession.host_state.in_(("claimed", "connected")),
        )
        .values(host_heartbeat_at=now)
        .returning(DemoSession.id)
        .execution_options(synchronize_session=False)
    ).first()
    return got is not None


def release(db: Session, session_id: uuid.UUID, worker_id: str) -> None:
    db.execute(
        update(DemoSession)
        .where(
            DemoSession.id == session_id,
            DemoSession.host_worker_id == worker_id,
            DemoSession.host_state.in_(("claimed", "connected")),
        )
        .values(host_state="none", host_worker_id=None, host_heartbeat_at=None)
        .execution_options(synchronize_session=False)
    )


def mark_fallback(db: Session, session_id: uuid.UUID, worker_id: str, reason: str) -> None:
    session = db.get(DemoSession, session_id, with_for_update=True)
    if session is None or session.host_worker_id != worker_id:
        return
    session.host_state = "fallback"
    lifecycle.event(db, session, "host.fallback", "ai-host", {"reason": reason[:200]})
    if session.status == "live":
        # Spec runbook: mark the session DEGRADED and never claim it completed. The session page
        # shows the team that the AI host could not continue; the scheduler ends it at end time.
        lifecycle.transition(db, session, "degraded", "ai-host", "HOST_UNAVAILABLE")


class HostEngine:
    def __init__(
        self,
        db_engine: Engine,
        session_id: uuid.UUID,
        room: RoomClient,
        worker_id: str,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        step_seconds: int = 40,
        browser_factory: BrowserFactory | None = None,
        store: ObjectStore | None = None,
    ) -> None:
        self.db_engine, self.session_id, self.room = db_engine, session_id, room
        self.worker_id, self.clock, self.step_seconds = worker_id, clock, step_seconds
        # (identity, name, text, received at wall-clock time)
        self.questions: deque[tuple[str, str, str, datetime]] = deque(maxlen=MAX_QUEUE)
        self.disclosed = False
        self.last_step_at: datetime | None = None
        self.snap: dict[str, Any] = {}
        self.host_name = "AI host"
        self.greet: deque[str] = deque(maxlen=MAX_QUEUE)
        self.greeted: set[str] = set()
        self.last_question: dict[str, datetime] = {}
        self.browser_factory = browser_factory
        self.browser: BrowserLike | None = None
        self.browser_broken = False
        # Guests need time to read each screenshot before the next action replaces it.
        self.action_dwell = get_settings().browser_action_dwell_seconds
        self.sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
        # Hard limit on browser start-up and on each action, beyond Playwright's own timeouts.
        self.browser_deadline = get_settings().browser_action_timeout_ms / 1000 + 5
        self.store = store or ObjectStore(get_settings().storage_dir)
        self.room.on_data(self._on_data)
        self.room.on_join(self._on_join)

    # --- inbound -----------------------------------------------------------------------------
    def _on_data(self, identity: str, name: str, topic: str, payload: dict[str, Any]) -> None:
        if topic != "question" or identity == HOST_IDENTITY:
            return
        text = str(payload.get("text", "")).strip()[:MAX_QUESTION]
        if not text:
            return
        now = self.clock()
        last = self.last_question.get(identity)
        if last is not None and now - last < QUESTION_GAP:
            return  # one question per guest every few seconds; the rest are dropped
        self.last_question[identity] = now
        self.questions.append((identity, name[:60], text, datetime.now(UTC)))

    def _on_join(self, identity: str, name: str) -> None:
        # Greet each guest once; staff (observers, co-hosts) are not announced to the room.
        if identity == HOST_IDENTITY or identity.startswith("staff-") or identity in self.greeted:
            return
        self.greeted.add(identity)
        self.greet.append(name[:60] or "there")

    # --- lifecycle ---------------------------------------------------------------------------
    def token(self) -> str:
        with Session(self.db_engine) as db:
            session = db.get(DemoSession, self.session_id)
            assert session is not None
            name = room_name(session)
        return adapter_mod.get_adapter().token(name, HOST_IDENTITY, self.host_name, "ai-host")

    def _owned(self, session: DemoSession) -> bool:
        return session.host_worker_id == self.worker_id and session.host_state in (
            "claimed",
            "connected",
        )

    async def start(self) -> None:
        """Connect (the caller retries/falls back), then disclose. Raises LostLease if another
        worker took the session meanwhile."""
        with Session(self.db_engine) as db:
            session = db.get(DemoSession, self.session_id)
            assert session is not None
            if not self._owned(session):
                raise LostLease()
            demo = db.get(DemoConfig, session.demo_config_id)
            assert demo is not None
            self.snap = sessions.published(db, demo, session.demo_version)
            host = self.snap.get("host") or {}
            self.host_name = str(host.get("name") or "AI host")
            name, capacity = room_name(session), session.capacity
        adapter = adapter_mod.get_adapter()
        # The adapter talks to the room server synchronously: keep the event loop (and the other
        # sessions' heartbeats) free while it does.
        await asyncio.to_thread(adapter.ensure_room, name, capacity + 4)
        await self.room.connect(adapter.url, await asyncio.to_thread(self.token))
        with Session(self.db_engine) as db, db.begin():
            session = db.get(DemoSession, self.session_id, with_for_update=True)
            assert session is not None
            if not self._owned(session):
                raise LostLease()
            seen = db.scalar(
                select(func.count()).where(
                    DemoEvent.session_id == session.id, DemoEvent.event_type == "host.joined"
                )
            )
            session.room_ref, session.provider_mode = name, adapter.capabilities().mode
            session.host_state = "connected"
            session.host_heartbeat_at = self.clock()
            lifecycle.event(
                db,
                session,
                "host.rejoined" if seen else "host.joined",
                "ai-host",
                {"worker": self.worker_id},
            )
        await self._disclose()

    async def _disclose(self) -> None:
        if not self.disclosed:
            self.disclosed = await self._say(
                "chat", {"kind": "disclosure", "text": self.snap["disclosure"]}, "host.disclosed"
            )

    async def tick(self) -> bool:
        """One pass. Returns False when the host is done with this session."""
        now = self.clock()
        with Session(self.db_engine) as db, db.begin():
            session = db.get(DemoSession, self.session_id)
            if session is None or session.status not in OPEN or session.host_state == "ended":
                return False
            if not heartbeat(db, self.session_id, self.worker_id, now):
                return False
            if now >= session.end_at:
                return await self._finish(db, session)
            if session.status == "waiting" and now >= session.start_at and self._attendees(db):
                lifecycle.claim(db, session.id, "waiting", "live", now=now)
        await self._disclose()
        while self.greet:
            if not await self._welcome(self.greet[0]):
                break
            self.greet.popleft()
        await self._next_step(now)
        await self._serve_guests()
        return True

    _paused_recorded = False

    def _attendees(self, db: Session) -> int:
        return (
            db.scalar(
                select(func.count()).where(
                    DemoParticipant.session_id == self.session_id,
                    DemoParticipant.role == "attendee",
                    DemoParticipant.left_at.is_(None),
                )
            )
            or 0
        )

    async def _finish(self, db: Session, session: DemoSession) -> bool:
        if session.status == "live":
            lifecycle.transition(db, session, "completed", "ai-host", "Scheduled end")
        elif session.status == "degraded":
            lifecycle.transition(db, session, "failed", "ai-host", "HOST_FAILED")
        session.host_state = "ended"
        invites.revoke_all(db, session)
        await self.close_browser()
        try:
            await asyncio.to_thread(adapter_mod.get_adapter().close_room, room_name(session))
        except Exception:  # noqa: BLE001 — the room empties and expires on its own
            log.warning("could not close room for %s", self.session_id)
        try:
            await self.room.disconnect()
        except Exception:  # noqa: BLE001 — the room is closing anyway
            pass
        return False

    async def _welcome(self, name: str) -> bool:
        """Data messages are not stored, so a newcomer gets the AI notice and the current step."""
        said = await self._say(
            "chat",
            {"kind": "disclosure", "text": f"Welcome, {name}. {self.snap['disclosure']}"},
            "host.greeted",
            data={},
        )
        with Session(self.db_engine) as db:
            current = db.scalar(
                select(DemoSession.current_step).where(DemoSession.id == self.session_id)
            )
        steps = self.snap.get("steps", [])
        if said and current is not None and 0 <= current < len(steps):
            await self._say("stage", self._stage(current), "step.reshown", data={"index": current})
        return said

    def _stage(self, index: int) -> dict[str, Any]:
        steps = self.snap.get("steps", [])
        st = steps[index]
        cfg = st.get("config") or {}
        return {
            "index": index,
            "total": len(steps),
            "kind": st["kind"],
            "title": st["title"],
            "text": cfg.get("text") or cfg.get("prompt") or "",
            "asset_id": cfg.get("asset_id"),
            "url": cfg.get("url"),
        }

    async def _next_step(self, now: datetime) -> None:
        steps = self.snap.get("steps", [])
        with Session(self.db_engine) as db:
            session = db.get(DemoSession, self.session_id)
            if session is None or session.status not in ("live", "degraded"):
                return
            nxt = session.current_step + 1
        if nxt >= len(steps):
            return
        if self.last_step_at and now - self.last_step_at < timedelta(seconds=self.step_seconds):
            return
        if await self._say("stage", self._stage(nxt), "step.shown", step=nxt):
            self.last_step_at = now
            await self._run_actions(nxt)

    # --- browser demo (P10) ----------------------------------------------------------------------
    async def close_browser(self) -> None:
        browser, self.browser = self.browser, None
        if browser is not None:
            try:
                await asyncio.wait_for(browser.close(), 20)  # inner close is bounded at 10 s
            except Exception:  # noqa: BLE001 — the process is going away either way
                log.warning("browser close failed for %s", self.session_id)

    def _on_blocked(self, url: str, reason: str) -> None:
        with Session(self.db_engine) as db, db.begin():
            session = db.get(DemoSession, self.session_id)
            if session is not None:
                lifecycle.event(
                    db,
                    session,
                    "browser.blocked",
                    "ai-host",
                    {"url": url[:300], "reason": reason[:200]},
                )

    def _caption(self, action: Any, text: str | None) -> str:
        who = self.host_name
        if isinstance(action, OpenAction):
            return f"{who} opened {action.label}"
        if isinstance(action, ClickAction):
            return f"{who} clicked {action.label}"
        if isinstance(action, FillAction):
            return f"{who} typed “{action.value}” into {action.label}"
        assert isinstance(action, InspectAction)
        return f"{who} pointed at {action.label}" + (f": {text}" if text else "")

    async def _run_actions(self, index: int) -> None:
        step = self.snap.get("steps", [])[index]
        raw = (step.get("config") or {}).get("actions") or []
        if not raw or self.browser_factory is None or self.browser_broken:
            return
        actions = TypeAdapter(list[Action]).validate_python(raw)
        try:
            await self._do_actions(index, actions)
        except Exception as exc:  # noqa: BLE001 — a broken browser never ends the demo
            reason = "timed out" if isinstance(exc, TimeoutError) else str(exc)[:300]
            log.warning("browser failed for %s: %s", self.session_id, reason)
            await self._browser_failed(index, reason or type(exc).__name__)
        finally:
            # The step's own time starts once its actions are done.
            self.last_step_at = self.clock()

    async def _do_actions(self, index: int, actions: list[Any]) -> None:
        assert self.browser_factory is not None
        tools = self.snap.get("tools") or {}
        if self.browser is None:
            self.browser = self.browser_factory(
                list(tools.get("allowed_domains", [])),
                list(get_settings().demo_sandbox_origins),
                self._on_blocked,
            )
            await asyncio.wait_for(self.browser.start(), self.browser_deadline)
        for i, action in enumerate(actions):
            if i > 0:
                await self.sleep(self.action_dwell)
                await self._serve_guests()  # questions and newcomers do not wait for the step
            with Session(self.db_engine) as db, db.begin():
                if not heartbeat(db, self.session_id, self.worker_id, self.clock()):
                    return  # our lease is gone
            with Session(self.db_engine) as db:
                if not ai_may_act(db, self.session_id):
                    return  # a person took over: the rest of the step is theirs
                end_at = db.scalar(
                    select(DemoSession.end_at).where(DemoSession.id == self.session_id)
                )
                if end_at is not None and self.clock() >= end_at:
                    return  # the slot is over: the next tick ends the session
            result = await asyncio.wait_for(self.browser.run(action), self.browser_deadline)
            with Session(self.db_engine) as db:
                if not ai_may_act(db, self.session_id):
                    return  # ended or taken over while it ran: keep nothing from it
            caption = self._caption(action, result.text)
            key, _sha = await asyncio.to_thread(self.store.put, self.tenant_id(), result.png)
            with Session(self.db_engine) as db, db.begin():
                shot = DemoShot(
                    tenant_id=self.tenant_id(),
                    session_id=self.session_id,
                    object_key=key,
                    caption=caption,
                    page_url=result.url[:500],
                    size_bytes=len(result.png),
                )
                db.add(shot)
                db.flush()
                shot_id = str(shot.id)
            payload = {
                **self._stage(index),
                "kind": "browser",
                "caption": caption,
                "shot_id": shot_id,
            }
            said = await self._say(
                "stage",
                payload,
                "browser.action",
                data={"action": action.type, "label": action.label, "shot_id": shot_id},
            )
            if not said:
                return
            with Session(self.db_engine) as db, db.begin():
                usage.record(
                    db,
                    self.tenant_id(),
                    "browser.action",
                    "local-browser",
                    "LOCAL",
                    "action",
                    1,
                    f"browser:{self.session_id}:{index}:{i}",
                    source_ref=str(self.session_id),
                    metadata={"action": action.type},
                )

    async def _serve_guests(self) -> None:
        while self.greet:
            if not await self._welcome(self.greet[0]):
                break
            self.greet.popleft()
        for _ in range(min(ANSWERS_PER_TICK, len(self.questions))):
            await self._answer(*self.questions.popleft())

    async def _browser_failed(self, index: int, reason: str) -> None:
        """Spec: stop the browser and continue with the approved step content."""
        self.browser_broken = True
        await self.close_browser()
        with Session(self.db_engine) as db, db.begin():
            session = db.get(DemoSession, self.session_id)
            if session is not None:
                lifecycle.event(
                    db,
                    session,
                    "browser.failed",
                    "ai-host",
                    {"step": index, "reason": reason[:300]},
                )
        await self._say("stage", self._stage(index), "step.reshown", data={"index": index})

    _tenant: uuid.UUID | None = None

    def tenant_id(self) -> uuid.UUID:
        if self._tenant is None:
            with Session(self.db_engine) as db:
                self._tenant = db.scalar(
                    select(DemoSession.tenant_id).where(DemoSession.id == self.session_id)
                )
        assert self._tenant is not None
        return self._tenant

    def _person_presenting_at(self, at: datetime) -> bool:
        """Who was in control when the question arrived decides who answers it."""
        with Session(self.db_engine) as db:
            last = db.scalar(
                select(DemoEvent.event_type)
                .where(
                    DemoEvent.session_id == self.session_id,
                    DemoEvent.event_type.in_(("control.taken_over", "control.returned")),
                    DemoEvent.occurred_at <= at,
                )
                .order_by(DemoEvent.occurred_at.desc(), DemoEvent.seq.desc())
                .limit(1)
            )
        return last == "control.taken_over"

    async def _answer(self, identity: str, name: str, text: str, received_at: datetime) -> None:
        if self._person_presenting_at(received_at):
            with Session(self.db_engine) as db, db.begin():
                session = db.get(DemoSession, self.session_id)
                if session is not None:
                    lifecycle.event(
                        db,
                        session,
                        "question.asked",
                        "guest",
                        {"by": identity, "text": text, "for_presenter": True},
                    )
            return
        with Session(self.db_engine) as db:
            tenant_id = db.scalar(
                select(DemoSession.tenant_id).where(DemoSession.id == self.session_id)
            )
            ids = [uuid.UUID(k["id"]) for k in self.snap.get("knowledge", [])]
            assert tenant_id is not None
            result = answer_from_sources(db, tenant_id, ids, text)
        payload = {
            "kind": "answer",
            "question": text,
            "asked_by": name,
            "text": result["text"],
            "sources": result["sources"],
            "abstained": result["abstained"],
        }
        await self._say(
            "chat",
            payload,
            "answer.given",
            pre=("question.asked", {"by": identity, "text": text}),
            data={
                "abstained": result["abstained"],
                "sources": result["sources"],
                "question": text,
                "answer": str(result["text"])[:1000],
            },
        )

    async def _say(
        self,
        topic: str,
        payload: dict[str, Any],
        event_type: str,
        step: int | None = None,
        pre: tuple[str, dict[str, Any]] | None = None,
        data: dict[str, Any] | None = None,
    ) -> bool:
        try:
            with Session(self.db_engine) as db, db.begin():
                if not ai_may_act(db, self.session_id, lock=True):
                    session = db.get(DemoSession, self.session_id)
                    if session is not None:
                        if not self._paused_recorded:
                            lifecycle.event(
                                db, session, "host.paused", "ai-host", {"skipped": event_type}
                            )
                        if pre:
                            # A person is presenting: the question is theirs (they see it in the
                            # staff room); the AI does not answer it later.
                            lifecycle.event(
                                db, session, pre[0], "guest", {**pre[1], "for_presenter": True}
                            )
                    self._paused_recorded = True
                    return False
                session = db.get(DemoSession, self.session_id)
                assert session is not None
                if session.host_worker_id != self.worker_id or session.host_state != "connected":
                    return False  # our lease is gone: another worker hosts this session
                self._paused_recorded = False
                if pre:
                    lifecycle.event(db, session, pre[0], "guest", pre[1])
                message = {"type": topic, "from": HOST_IDENTITY, "name": self.host_name, **payload}
                try:
                    # Bounded: a takeover waits on this row lock, never on a stalled network.
                    await asyncio.wait_for(self.room.publish(topic, message), PUBLISH_TIMEOUT)
                except TimeoutError as exc:
                    raise _PublishTimeout() from exc
                if step is not None:
                    session.current_step = step
                lifecycle.event(
                    db,
                    session,
                    event_type,
                    "ai-host",
                    data
                    if data is not None
                    else {k: payload.get(k) for k in ("index", "title", "kind")},
                )
        except _PublishTimeout:
            log.warning("publish timed out for %s; nothing recorded", self.session_id)
            return False
        return True
