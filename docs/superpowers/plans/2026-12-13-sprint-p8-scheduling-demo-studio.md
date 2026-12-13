# Sprint P8 — Scheduling and Demo Studio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A business configures a reusable demo (objective, audience, duration, host agent, approved knowledge, typed flow steps, assets, access rules), previews it (clearly PREVIEW), publishes an immutable version, and then either shares a **booking link** (visitors pick a free slot → their own session + personal invite) or schedules a **shared group session** (one link, capacity, expiry). Invitees open a public join page without an account, see the AI-host disclosure and recording policy, and enter a lobby. A scheduler moves sessions through their lifecycle exactly once, sends reminders, and records no-shows to the CRM.

**Architecture:** New module `app/modules/demos/` (configs, versions, steps, assets, preview, publish), `app/modules/scheduling/` (availability, slot engine, bookings, conflict check under a per-tenant advisory lock), and `app/modules/demos/sessions.py` + `invites.py` + `lifecycle.py` (state machine, hashed tokens, participants, append-only `demo_events`). The scheduler is a worker pass (`lifecycle.tick`) that claims due sessions with a conditional `UPDATE … WHERE status = … RETURNING` so two workers can never both start one. Invitation/reminder emails go to Mailpit through the P7 SMTP adapter via the task outbox (`demo.email` task, sent outside DB transactions, deterministic Message-ID). The meeting room and AI host are P9: in P8 a session reaches WAITING (lobby open) and the room is labelled `PLANNED`.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, Postgres 18 (`pg_advisory_xact_lock`), `zoneinfo`, Mailpit, Next.js 16 / React 19, Playwright.

**Spec:** `docs/reference/compendium.txt` — P8 tasks (5079–5096, 5274–5283), FR-SCHED-001…006 (1396–1402), DEMO-001…007/012 (1404–1418), J-04 (1640–1660), data model (2755–2787), API (3120–3140), UX rules (3521–3529), editor + public page (3619–3640), Demo Studio module (3768–3850), test focus (4599), EP-12/EP-13 (5999–6035).

## Global Constraints

- Lifecycle verbatim: `DRAFT -> PUBLISHED -> SCHEDULED -> PREPARING -> WAITING -> LIVE -> COMPLETED`, terminal `CANCELLED`, `NO_SHOW`, `FAILED`; `DEGRADED` recovers to LIVE or ends FAILED. "State changes are atomic, audited and idempotent." (DRAFT/PUBLISHED belong to the config; sessions start at SCHEDULED.)
- "Publishing creates immutable version snapshot; editing a published demo creates a new draft/version." "Session records config version; recording off by default; tool/network access is explicit."
- "Demo preview uses isolated seeded context and clearly indicates PREVIEW." "Draft autosave must show save status and version."
- `demo_invites`: "No raw bearer token stored" — `token_hash`, `expires_at`, `max_uses`, `use_count`, `revoked_at`. Participant token "is separate and hashed".
- Booking link: "exposes only approved slots and demo description … must not expose all tenant bookings or private attendee data." Each booking "creates a distinct session and attendee-specific invitation."
- Shared link: "Anyone with the link is not automatically entitled to unlimited access; token scope, expiration, capacity, abuse controls and any required registration still apply."
- FR-SCHED: availability, working hours, holidays, buffers, duration, booking window; book/reschedule/cancel "with idempotency and conflict recheck"; "timezone-aware invitations and UTC storage"; reminders and no-show/follow-up; "no silent double booking"; DST tests.
- "Schedule page displays timezone and UTC equivalent." "Link page shows access mode, expiration, max uses and revocation control." "Public join page discloses AI host and recording/transcription policy before joining." Public pages are mobile-responsive.
- Public invite endpoints are "scoped and rate-limited"; unknown/expired/revoked tokens get the same generic answer.
- Provider modes shown, never hidden: the meeting room is `PLANNED` (P9), email `LOCAL`.
- Envelope `{data, meta}`, `AppError`, composite tenant FKs, `op.f()` check names, append-only tables get an UPDATE/DELETE trigger, ruff/mypy/eslint/prettier clean.

## Review Focus

1. Two visitors book the last free slot at the same moment → exactly one succeeds, the other gets 409 SLOT_TAKEN (Task 4/6, threaded test).
2. Two scheduler workers tick at the same time → each session transition and each reminder happens once (Task 8).
3. A slot at 09:00 Europe/London the week before and after the 2027-03-28 DST change → correct UTC (08:00 vs 09:00 → 09:00Z/08:00Z) and shown back in the visitor's timezone (Task 4).
4. Invite token expired / revoked / used up / for a cancelled session / from another tenant's session → the same 404 INVITE_UNAVAILABLE, nothing written (Task 7).
5. Editing a demo after publishing → existing sessions keep their version; the published snapshot never changes (Task 3).

---

### Task 1: Schema (P8-01, P8-03, P8-05)

**Files:** Create `app/modules/demos/{__init__,models}.py`, `app/modules/scheduling/{__init__,models}.py`, migration `0020_p8_demos_scheduling.py`; modify `app/db/models.py`, `app/core/permissions.py`, `tests/conftest.py` (APP_TABLES). Test `tests/integration/test_demo_schema.py`.

**Produces:**
- `DemoConfig(tenant_id, business_id, name, description, objective, audience, demo_type, duration_minutes 10–120, locale, host_agent_id?, disclosure_text, knowledge_source_ids uuid[], tools_json, access_json, policies_json, fallback_json, revision int, status draft|published|archived, current_version int?, has_changes bool)`. demo_type ∈ `software, api_sandbox, media, product_media, education, services`.
- `DemoStep(tenant_id, demo_config_id, sequence, kind welcome|discovery|section|qa|closing, title, config_json)` unique (config, sequence).
- `DemoAsset(tenant_id, demo_config_id, filename, object_key, media_type, size_bytes, checksum)`.
- `DemoVersion(tenant_id, demo_config_id, version, snapshot_json, published_by, published_at)` unique (config, version); append-only trigger.
- `AvailabilitySchedule(tenant_id unique, timezone, weekly_json {"mon":[["09:00","17:00"]],…}, holidays date[], buffer_minutes, min_notice_minutes, booking_window_days, max_concurrent default 1)`.
- `BookingLink(tenant_id, demo_config_id, link_key unique, revoked_at?)`.
- `DemoSession(tenant_id, demo_config_id, demo_version, mode booking|shared, start_at, end_at, timezone, status, capacity, lobby_minutes, late_join_minutes, room_ref?, provider_mode 'PLANNED', reminder_sent_at?, started_at?, ended_at?, end_reason?)`; status ∈ `scheduled, preparing, waiting, live, degraded, completed, cancelled, no_show, failed`.
- `Booking(tenant_id, session_id unique, booking_link_id, contact_id?, attendee_name, attendee_email, attendee_timezone, idempotency_key, status confirmed|cancelled)` unique (tenant_id, idempotency_key).
- `DemoInvite(tenant_id, session_id, token_hash unique, role attendee|observer|cohost, label, expires_at, max_uses, use_count, revoked_at?)`.
- `DemoParticipant(tenant_id, session_id, invite_id, token_hash unique, display_name, email?, role, consent_state, joined_at, left_at?)`.
- `DemoEvent(tenant_id, session_id, event_type, occurred_at, actor_ref, data_redacted json)` append-only.
- Permissions: `demo.read` ALL_ROLES; `demo.manage` owner/admin/sales_manager; `demo.schedule` + sales_member; `schedule.manage` MANAGERS.

- [ ] Failing tests: `test_demo_version_is_append_only`, `test_demo_event_is_append_only`, `test_booking_idempotency_key_unique_per_tenant`, `test_session_rejects_cross_tenant_config`, `test_invite_token_hash_unique`. Run → FAIL.
- [ ] Models + migration (autogenerate `--rev-id 0020`, hand-add triggers with `op.f()`); tests pass; round-trip 0019↔0020; `alembic check` clean. Commit `P8: demo studio and scheduling schema`.

### Task 2: Demo configs, steps and assets (P8-01, P8-02 API)

**Files:** Create `app/modules/demos/{schemas,service,validation,routes}.py`; register router. Test `tests/integration/test_demos_api.py`.

**Produces:** `POST/GET /demos`, `GET/PATCH /demos/{id}` (PATCH carries `revision`; mismatch → 409 STALE_REVISION; success bumps revision, sets `has_changes` when published), `PUT /demos/{id}/steps` (whole ordered list), `POST /demos/{id}/clone`, `POST/GET /demos/{id}/assets`, `DELETE /demos/{id}/assets/{asset_id}`, `GET /demos/{id}/assets/{asset_id}/content` (tenant-authenticated only). New demos get the default flow Welcome → Discovery → Section → Q&A → Closing and recording off. `validation.problems(db, config) -> list[Problem(code, field, message)]`: host agent active in tenant; knowledge ids are approved sources of this tenant; ≥1 welcome and 1 closing step; section `asset_id` belongs to this demo; section `url` host in `tools_json.allowed_domains`; `capacity` 1–50.
Assets: pdf/png/jpeg/webp/mp4 by magic bytes, ≤ 25 MB → 413/415.

- [ ] Tests: create returns default flow + `revision 1`; stale PATCH → 409; steps replace and reorder; asset magic-byte reject; asset from another demo rejected in a step; cross-tenant GET → 404; sales_member cannot create (403); clone copies steps not versions. RED → implement → GREEN. Commit `P8: demo configuration API`.

### Task 3: Preview and publish (P8-02)

**Files:** Create `app/modules/demos/preview.py`; extend routes. Test `tests/integration/test_demo_publish.py`.

**Produces:** `POST /demos/{id}/preview {question?}` → `{mode:"PREVIEW", disclosure, host:{name, version}, steps:[resolved], knowledge:[{title, version}], answer?:{text, sources|abstained}, problems}`; no rows written, no session. `POST /demos/{id}/publish` → 422 `DEMO_INVALID` with `details=problems`, else snapshot (config + steps + agent version + knowledge versions) into `DemoVersion(version+1)`, status published, has_changes false. `GET /demos/{id}/versions`.

- [ ] Tests: preview answers from approved knowledge with source, abstains otherwise, writes nothing; publish invalid → 422 with codes; publish → v1; edit after publish keeps v1 snapshot byte-equal and sets has_changes; second publish → v2. RED → GREEN. Commit `P8: demo preview and immutable publishing`.

### Task 4: Availability and the slot engine (P8-03)

**Files:** Create `app/modules/scheduling/{availability,slots,routes,schemas}.py`. Test `tests/unit/test_slots.py`, `tests/integration/test_availability_api.py`.

**Produces:** `GET/PUT /scheduling/availability` (validates IANA tz, `HH:MM` ranges, buffer 0–120, notice 0–10080, window 1–90). `slots.free_slots(schedule, duration, busy:list[(start,end)], now, days) -> list[datetime]` (UTC, 30-min grid in the schedule's local time, skips holidays, respects notice/window/buffers, nonexistent/ambiguous local times resolved by zoneinfo `fold=0` and dropped if they don't round-trip). `scheduling.reserve(db, tenant_id, start, end) -> None` takes `pg_advisory_xact_lock(hashtext('slots:'||tenant))`, counts overlapping (buffer-padded) non-terminal sessions, raises 409 `SLOT_TAKEN` at `max_concurrent`.

- [ ] Unit tests: DST pair (Europe/London 2027-03-22 vs 2027-03-29 09:00 → 09:00Z / 08:00Z); holiday skipped; buffer blocks adjacent slot; notice/window edges; America/New_York spring-forward 02:30 never offered. Integration: threaded double-reserve → one success, one SLOT_TAKEN. RED → GREEN. Commit `P8: availability, slots and conflict check`.

### Task 5: Sessions, invites and booking links (P8-04, P8-05, P8-07 state machine)

**Files:** Create `app/modules/demos/{sessions,invites,lifecycle}.py`, `session_routes.py`. Test `tests/integration/test_demo_sessions.py`, `tests/unit/test_lifecycle.py`.

**Produces:** `lifecycle.transition(db, session, to, actor, data) ` — allowed map from the spec; illegal → 409 `ILLEGAL_TRANSITION`; writes a `DemoEvent`. `POST /demos/{id}/sessions {start_at, timezone, capacity, max_uses?, expires_at?}` (published only, `reserve`, records `demo_version`, creates the shared invite; raw token returned once as `join_url`). `POST /demos/{id}/booking-link` (new key, revokes previous), `DELETE` revokes. `GET /demo-sessions`, `GET /demo-sessions/{id}` (invites without tokens, participants, start in UTC + tz), `POST /demo-sessions/{id}/cancel` (revokes invites, event, email to booked attendee), `POST /demo-sessions/{id}/invites {role, label, max_uses}` (observer/co-host grants), `POST /demo-invites/{id}/revoke`, `GET /demo-sessions/{id}/events`.
Tokens: `secrets.token_urlsafe(24)`, sha256 stored.

- [ ] Tests: unpublished → 422; overlapping second session → 409; session pins version; token stored only as hash; cancel revokes invites; illegal transition (completed→live) → 409; events append. RED → GREEN. Commit `P8: demo sessions, invites and booking links`.

### Task 6: Public booking (P8-06 booking mode)

**Files:** Create `app/modules/scheduling/{booking,public_routes}.py`, `app/modules/demos/emails.py`. Test `tests/integration/test_public_booking.py`.

**Produces:** `GET /public/book/{key}?tz=` → business name, demo title/description/duration, AI disclosure, privacy notice, slots (UTC + local label). `POST /public/book/{key}` (header `Idempotency-Key` required) `{start_at, name, email, timezone}` → creates session (mode booking, capacity 1), `Booking`, personal invite (max_uses 5, expires end+60m); same key + same body → same result (200), different body → 409 `IDEMPOTENCY_MISMATCH`; re-checks the slot is still offered and `reserve`s. Links `contact_id` if a contact with that email exists in the tenant (+ activity `demo.booked`); never creates leads. Queues a `demo.email` task (confirmation with join link + time in the visitor's tz and UTC) unless the address is suppressed. `POST /public/demo-invites/{token}/reschedule {start_at}` and `/cancel` for the booking's own invite.
Rate limit: 10 bookings / key / hour, 30 GETs / key / minute (DB counts / in-process window) → 429.

- [ ] Tests: book → session+invite+email task; replay same key → same session, one row; concurrent same slot → 409 for one; past/unoffered slot → 422; revoked link → 404; reschedule moves start (conflict rechecked) and keeps invite; cancel frees the slot; suppressed email → no task; response never contains other bookings. RED → GREEN. Commit `P8: public booking with idempotency and conflict recheck`.

### Task 7: Public join and lobby (P8-06 join, DEMO-006/007)

**Files:** Create `app/modules/demos/{join,public_routes}.py`. Test `tests/integration/test_public_join.py`.

**Produces:** `GET /public/demo-invites/{token}` → business, demo title, start (UTC + tz), status, AI-host disclosure, recording "off", privacy notice, role, `registration` fields. `POST …/join {display_name, email?, consent:true}` → atomic `UPDATE demo_invites SET use_count=use_count+1 WHERE … use_count<max_uses AND revoked_at IS NULL AND expires_at>now RETURNING`; capacity check counts attendees not left; window: from `start - lobby_minutes` to `start + late_join_minutes`; returns participant token (hashed in DB) + lobby state. `GET /public/demo-lobby` (header `X-Participant-Token`) → session status + `room: PLANNED` message; `POST /public/demo-invites/{token}/leave` sets left_at. Every failure of the token → 404 `INVITE_UNAVAILABLE` (same body); too early → 409 `LOBBY_NOT_OPEN` with opens_at; full → 409 `SESSION_FULL`; late → 409 `LATE_JOIN_CLOSED`. Join/leave write `DemoEvent`s with redacted data (no email).

- [ ] Tests: the five Review Focus #4 cases; max_uses race (threads) never exceeds; consent required; rejoin with participant token does not consume a use; lobby before window → 409. RED → GREEN. Commit `P8: public join page API and lobby`.

### Task 8: Scheduler (P8-07, FR-SCHED-004)

**Files:** Create `app/modules/demos/scheduler.py`; modify `orchestration/worker.py` (call `scheduler.tick`, handle `demo.email`). Test `tests/integration/test_demo_scheduler.py`.

**Produces:** `tick(engine, now) -> TickResult`: (1) `scheduled → preparing` at `start - lobby_minutes - 5m`, (2) `preparing → waiting` at `start - lobby_minutes` (lobby open), (3) at `start + late_join_minutes`: no attendee joined → `no_show` (CRM activity `demo.no_show` "Suggest rebooking" when contact linked); (4) at `end_at` still waiting → `failed` with `HOST_NOT_AVAILABLE` (AI host arrives in P9); (5) reminder email 24 h before when booked earlier than that — each via conditional UPDATE so only the claiming worker acts. `demo.email` dispatch: SMTP outside transactions, Message-ID `<email-task-id@aisw.local>`, reconcile via Mailpit on retry.

- [ ] Tests: each transition at its time; two `tick`s in threads → one transition event, one reminder task; cancelled session untouched; no-show writes activity; email task idempotent on retry. RED → GREEN. Commit `P8: session scheduler, reminders and no-show`.

### Task 9: Web — Demo Studio (UX-020, editor, preview, availability)

**Files:** `apps/web/src/features/demos/` (types, format + tests, DemoList, DemoEditor with autosave "Saving… / Saved · revision N · v2 published / unpublished changes", FlowBuilder, AssetPanel, PreviewPanel with PREVIEW banner, PublishBar showing problems), `features/scheduling/AvailabilityForm.tsx`; pages `(workspace)/demos`, `demos/[id]`, `demos/availability`; nav "Demo Studio".

- [ ] vitest for format helpers (status labels, tz/UTC formatting, problem text); typecheck, lint. Commit `P8: Demo Studio web`.

### Task 10: Web — links, sessions and public pages

**Files:** `features/demos/{LinksPanel,ScheduleForm,SessionList,SessionDetail}.tsx` (access mode, expiry, max uses, revoke, one-time link reveal, tz + UTC), pages `(workspace)/demo-sessions`, `[id]`; public `app/book/[key]/page.tsx` (slot picker in visitor tz, confirmation with join link), `app/join/[token]/page.tsx` (disclosure, recording off, privacy notice, consent, lobby polling). Mobile-responsive.

- [ ] typecheck, lint, vitest. Commit `P8: demo links, sessions and public pages`.

### Task 11: E2E, seed, docs

- [ ] `e2e/demo-studio.spec.ts`: publish demo → booking link → book from a second browser context → email in Mailpit → join via invite → lobby; schedule shared session → join from another context; revoke → denied.
- [ ] Seed: per demo tenant one published demo + availability (Mon–Fri 09:00–17:00 business tz) + booking link; idempotent; test.
- [ ] README P8 row; `make lint`, pytest, vitest, `make e2e`. Commit `P8: demo studio e2e, seed and docs`.
