# Sprint P9 — Meeting Transport and AI Host Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A published demo's session opens a real WebRTC room on a local LiveKit server; guests pass a device check and join; an AI host joins exactly once, discloses that it is an AI, walks through the published flow, answers questions from approved knowledge in text (or abstains), and a human co-host can take over (pausing the AI) and hand back. If the room or the host cannot run, guests get the static presentation.

**Architecture:** A `meeting` module wraps the transport behind a `MeetingAdapter` with a capability manifest (LiveKit adapter for real use, simulated adapter for tests). The API issues short-lived, role-scoped room tokens to admitted participants and to staff (observer/co-host). A separate AI host worker process claims due sessions exactly once (conditional UPDATE + heartbeat lease), connects to the room as `ai-host`, and drives a transport-agnostic `HostEngine` that records every step, question and answer as a `DemoEvent`. Takeover is a database state (`controller`) the engine checks before every action, so a takeover pauses the AI atomically.

**Tech Stack:** livekit-server 1.14 (Homebrew, `--dev`), Python `livekit` (rtc) + `livekit-api`, `livekit-client` (browser), FastAPI, SQLAlchemy 2, Alembic, Next.js 16, Playwright (Chromium fake media devices).

**Spec:** `docs/reference/compendium.txt` — P9 tasks (line ~5097), Sprint P9 items P9-01..08 (~5285), Session execution / Human control / Failure behaviour / Acceptance (~3810–3900), meeting room wireframe UX-025 (~3640), J-06 takeover (~1678), DEMO-008/010.

**User decisions (2026-12-13):** local LiveKit server (Homebrew) — switching to LiveKit Cloud must need only settings changes; AI host answers in text only (voice stays a disabled option behind the budget flag).

## Global Constraints

- Transport mode is shown to people: `LOCAL — LiveKit on this computer` (never claims cloud/live).
- Room tokens are short-lived (15 min, refreshable) and least-privilege per role: attendee publishes cam/mic/data; observer subscribes only (no publish, no data); co-host publishes and may take over; `ai-host` publishes data only.
- The AI host must join a session once; retries cannot create a second host.
- AI identity disclosure is the AI host's first room message and stays visible in the room header.
- Answers come only from the published version's approved knowledge; otherwise abstain and offer a person.
- Takeover pauses AI messages/steps before the human is confirmed in control; return-to-AI is an explicit action; the tenant emergency stop also pauses the AI.
- Guests never see tenant/CRM data; observer is read-only.
- All API times in UTC (`iso()`); no secrets committed (LiveKit dev key/secret are the public `devkey`/`secret` dev defaults, configured via `.env`).
- Voice: capability manifest reports `voice: false` with reason "budget flag off"; no voice provider is called.

## Review Focus

1. Two host workers poll at the same moment → exactly one claims the session; a crashed worker's lease (no heartbeat for 30 s) can be re-claimed, and the new host re-announces the disclosure once and records `host.rejoined` (Task 4).
2. Takeover arrives while the AI is between "decide" and "publish" → nothing from the AI is published after the takeover commits (engine re-checks controller under the session row lock right before publishing) (Task 4).
3. A participant token for a cancelled/ended session, a left participant, or another tenant's session → no room token (404/409), nothing written (Task 2).
4. LiveKit is not running → host retries a bounded number of times, then the session shows the static presentation; guests are told plainly; no "host joined" is recorded (Task 5).
5. Observer token cannot publish media or data (grant check on the JWT) (Task 2).

---

### Task 1: Meeting schema, settings and adapter (P9-01)

**Files:**
- Create: `services/api/app/modules/meeting/__init__.py`, `adapter.py` (MeetingAdapter protocol, Capabilities, LiveKitAdapter, SimulatedAdapter, `get_adapter()`), `migrations/versions/0022_p9_meeting.py`
- Modify: `app/core/config.py` (meeting_provider `livekit|simulated` default livekit; livekit_url `ws://127.0.0.1:7880`; livekit_api_url `http://127.0.0.1:7880`; livekit_api_key `devkey`; livekit_api_secret `secret`; host_step_seconds 40; voice_enabled False), `.env.example`, `Makefile` (`dev-livekit`, `dev-host`), `app/modules/demos/models.py` (DemoSession: room_name, host_state `none|claimed|connected|fallback|ended`, host_worker_id, host_heartbeat_at, controller `ai|human` default ai, controller_user_id, current_step int default -1)
- Test: `tests/unit/test_meeting_adapter.py`, `tests/integration/test_meeting_schema.py`

**Interfaces — Produces:** `Capabilities(provider, mode, video, audio, data, recording, voice, voice_reason)`; `MeetingAdapter.capabilities()`, `.ensure_room(name, max_participants)`, `.token(room, identity, name, role, ttl_seconds=900) -> str`, `.close_room(name)`, `.healthy() -> bool`; `get_adapter() -> MeetingAdapter`; `ROOM_GRANTS: dict[role, (can_publish, can_publish_data, can_subscribe)]` for roles attendee/observer/cohost/ai-host.

- [ ] Tests: token JWT (decode with secret) has room, identity, ttl ≤ 900, grants per role (observer: publish False, data False); capabilities for livekit = mode LOCAL, voice False with reason; simulated adapter mode SIMULATED; migration round-trip; check constraints on host_state/controller.
- [ ] Implement; `make dev-livekit` runs `livekit-server --dev --bind ${LIVEKIT_BIND:-127.0.0.1}`.
- [ ] Commit `P9: meeting adapter, settings and schema`.

### Task 2: Room tokens and capabilities API (P9-02 auth half)

**Files:** `app/modules/meeting/rooms.py`, `app/modules/meeting/routes.py` (staff), `app/modules/meeting/public_routes.py`; register in `app/api.py`. Test `tests/integration/test_room_tokens.py`.

**Interfaces — Produces:** `room_name(session) -> str` (`demo-<session id>`); `POST /api/v1/public/demo-room/token` (header X-Participant-Token) → `{url, token, room, identity, role, expires_at, provider_mode, host_state, controller, disclosure}`; `POST /api/v1/demo-sessions/{id}/room-token` body `{role: observer|cohost}` (demo.schedule) → same shape; `GET /api/v1/meeting/capabilities` (demo.read).

- [ ] Tests: admitted attendee gets attendee token only when session is waiting/live (else 409 ROOM_NOT_OPEN); left participant / cancelled session / unknown token → 404 PARTICIPANT_UNAVAILABLE; staff of another tenant → 404; observer token grants read-only; sales_member can get observer token; `provider_mode` becomes LOCAL; event `room.token_issued` without the token.
- [ ] Commit.

### Task 3: Takeover, return to AI, end session (P9-06)

**Files:** `app/modules/meeting/control.py`, routes in `meeting/routes.py`. Test `tests/integration/test_takeover.py`.

**Interfaces — Produces:** `takeover(db, tenant_id, session_id, user_id)` — conditional UPDATE controller ai→human under row lock, event `control.taken_over`; `return_to_ai(...)` refused 409 while tenant emergency stop is on, event `control.returned`; `end_session(...)` live→completed (or waiting→cancelled), host_state ended, event; `ai_may_act(db, session_id) -> bool` (controller == ai, not emergency-stopped, session waiting/live). Routes `POST /demo-sessions/{id}/takeover`, `/return-to-ai`, `/end` (demo.schedule).

- [ ] Tests: takeover twice → second is 409 ALREADY_HUMAN; return twice → 409; emergency stop → ai_may_act False and return refused; end closes room via adapter (simulated records it); observer-only role users (no demo.schedule) → 403.
- [ ] Commit.

### Task 4: Host engine and exactly-once claim (P9-04, P9-05, P9-07 logic)

**Files:** `app/modules/meeting/host.py` (`claim_due(db, worker_id, now) -> list[uuid]`, `heartbeat`, `release`; `HostEngine(session_id, room: RoomClient, clock)` with `start()`, `on_question(identity, text)`, `tick()`), `app/modules/meeting/transport.py` (`RoomClient` protocol: `connect`, `publish(topic, payload)`, `on_data(cb)`, `disconnect`; `FakeRoom` for tests). Test `tests/integration/test_host_engine.py`.

Rules: due = status waiting|live, host_state in (none) or (claimed/connected with heartbeat older than 30 s), start − lobby ≤ now < end. Engine `start`: publish `chat` disclosure (from the session's published snapshot) then `stage` welcome; `tick`: at start time transition waiting→live; advance one step every `host_step_seconds` (publish `stage {index,title,text,asset_id,url}`, event `step.shown`); at end → completed, `host_state=ended`, close room. Every publish goes through `_say` which locks the session row and re-checks `ai_may_act`; paused → event `host.paused_skip`, nothing published. Questions: event `question.asked` (no attendee email), answer via published-version knowledge (`answer_from_snapshot`) → `chat` message with sources, or abstain text + "A person can follow up", event `answer.given` {abstained, sources}. Rejoin after lease takeover → event `host.rejoined`, re-publish disclosure once.

- [ ] Tests: two threads claim → one id each claimed once; stale lease re-claimed; disclosure is first message; steps advance with a fake clock; answer cites source / abstains; takeover between steps → no further publishes, return → resumes; emergency stop → no publishes; end → completed + room closed.
- [ ] Commit.

### Task 5: LiveKit room client, host worker process, fallback (P9-02, P9-07)

**Files:** `app/modules/meeting/livekit_room.py` (RoomClient over `livekit.rtc`), `app/modules/meeting/host_worker.py` (`python -m app.modules.meeting.host_worker`: poll 2 s, claim, run each engine in an asyncio task, heartbeat 10 s, graceful shutdown releases claims), fallback: connect retries 3× with backoff (2, 4, 8 s) → `host_state=fallback`, event `host.fallback`, session stays waiting/live so guests see the static presentation. Add `livekit`, `livekit-api` deps. Test `tests/integration/test_livekit_live.py` (skipped unless LiveKit reachable; like the Mailpit test): worker engine + two guest rtc clients in a real room → both receive disclosure first and an answer to a question.

- [ ] Tests: fallback after connect failures with a failing RoomClient factory; live test.
- [ ] Commit.

### Task 6: Guest room UI with device check (P9-03)

**Files:** `apps/web/src/features/meeting/` (`DeviceCheck.tsx`, `Room.tsx`, `StaticPresentation.tsx`, `roomMessages.ts` + test, `types.ts`), `features/demos/JoinPage.tsx` (lobby → "Check camera and microphone" → room), public asset fetch with X-Participant-Token (`GET /api/v1/public/demo-room/assets/{id}`, added to Task 2's router with a test).

Room per UX-025: header (demo title, live status, elapsed, AI disclosure, `LOCAL — LiveKit on this computer`), AI host tile (AI badge), attendee tiles, stage panel (current step text/asset), chat + "Ask a question", Mic/Camera/Leave, connection banner (Reconnecting…/Disconnected), screen-reader live region for host messages. Device check: permission state, camera preview, mic level, "Join without camera/microphone". Fallback (`host_state=fallback` or room connect failure): StaticPresentation (published steps + assets, prev/next).

- [ ] vitest: `roomMessages` parses/validates host messages (stage/chat/control), ignores malformed; formatting helpers.
- [ ] Commit.

### Task 7: Staff room, observer/co-host, takeover UI (P9-06)

**Files:** `apps/web/src/app/(workspace)/demo-sessions/[id]/room/page.tsx`, `features/meeting/StaffRoom.tsx`, buttons on `SessionDetail.tsx` (Watch as observer, Join as co-host). Takeover requires confirmation ("The AI host will stop speaking and stop showing steps. You are in control.") then shows "AI paused — you are presenting"; Return to AI button; End session (confirm). Observer view has no takeover/publish controls.

- [ ] vitest for control state text; typecheck/lint.
- [ ] Commit.

### Task 8: E2E, docs, voice flag (P9-08)

**Files:** `apps/web/playwright.config.ts` (webServers: a second `livekit-server --dev` on port 7890 (ports set with `--config-body`); host worker against the test DB with `HOST_STEP_SECONDS=3`; Chromium `--use-fake-ui-for-media-stream --use-fake-device-for-media-stream`), `e2e/meeting.spec.ts`, README P9 row + how to run (`make dev-livekit`, `make dev-host`, LAN note), capability manifest shows voice off.

E2E: schedule a shared session ~6 min ahead (lobby open), two guest contexts join → device check → room; both see the AI disclosure first and a step; one asks a question → cited answer appears for both; staff joins as co-host → takeover (confirm) → AI paused banner and no new AI messages; return to AI; observer sees no takeover button; stop-host scenario covered by integration test (fallback) plus a UI test of StaticPresentation via a session with host_state=fallback.

- [ ] `make lint`, pytest, vitest, `make e2e` all green. Commit.
