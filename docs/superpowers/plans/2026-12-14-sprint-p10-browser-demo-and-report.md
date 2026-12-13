# Sprint P10 — Browser Demo and Post-Session Report Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** During a live demo the AI host drives a local sample product in an isolated browser (at least three real UI actions on synthetic data); guests see each action as a synchronised screenshot with a caption. When the session ends the owner gets a truthful report built from saved events (attendance, sections, Q&A with evidence, topics/objections, outcome, issues, usage and provider mode), can correct it, and approves the CRM activity and follow-up task. Every demo, meeting and AI action writes an idempotent usage event.

**Architecture:** A tiny sample product (`app.sample_product`, synthetic data, no database, port 8300) is the only site the browser may reach besides tenant-allowed public domains. Steps carry a validated `actions` list from a fixed registry (`open`, `click`, `fill`, `inspect`). The AI host worker runs one ephemeral Playwright Chromium per session (separate OS process, stripped environment, fresh context, every request checked by an egress guard that blocks private/loopback/metadata addresses except the configured sandbox origin) and stores a screenshot per action as a `DemoShot`; the stage message names the shot, and participants fetch it through token-scoped endpoints. A `usage` module holds the append-only ledger with a versioned prototype rate card. A `reports` builder derives `DemoReport` from `DemoEvent`s; owner edits are stored beside (not over) the generated version; approving CRM actions writes an `Activity` and a new `FollowUpTask`.

**Tech Stack:** Python Playwright (Chromium, async API) in the host worker, FastAPI, SQLAlchemy 2, Alembic, Next.js 16, Playwright E2E.

**Spec:** `docs/reference/compendium.txt` — P10 tasks/acceptance (~5114), Sprint P10 P10-01..08 (~5300), browser worker security (~4334), session record/failure behaviour (~3860–3885), post-demo report wireframe (~3657) and UX-026/027, usage event schema and ledger (~4167–4185), FR-BILL-001/003, NFR-COST-001, DEMO-011, ADR-010, EP-16 (~6085), investor script minutes 5–9 (~7010).

**User decision (2026-12-14):** the browser demo reaches guests as synchronised screenshots after each action (no live browser video in P10).

## Global Constraints

- Browser: one fresh context per session, no persistent profile, downloads/popups/service workers off, per-action timeout 10 s, whole browser killed when the session's host stops. Launched with an environment holding only `PATH`/`HOME`/`TMPDIR` — never database or API credentials (spec 2105).
- Egress: only `http`/`https`; a request is allowed if its origin equals a configured sandbox origin (`DEMO_SANDBOX_ORIGINS`, default `http://127.0.0.1:8300`) or its host is on the demo's `allowed_domains` **and** every resolved address is public. Loopback, RFC1918, link-local (169.254.0.0/16 incl. metadata), CGNAT, multicast and IPv6 equivalents are blocked. Blocked requests are aborted and recorded (`browser.blocked`).
- Actions only from the registry; `fill` values ≤ 200 chars and are recorded; at most 10 actions per step; a demo marked `read_only` may not `fill` outside the sandbox origin.
- Screenshots are stored under the storage dir, served only to participants/staff of that session, never public.
- Usage events are append-only, unique per `idempotency_key`, carry rate-card version `prototype-2026.12`, estimated cost and customer charge in minor units, currency `INR`, provider and mode.
- Report: labelled "Generated from this session's recorded events — not reviewed"; no fabricated attendance (counts come from participants who joined); owner corrections are versioned, the generated version is kept.
- Browser failure: stop the browser, record the issue, show the step's text/slide fallback, keep hosting.
- All times UTC via `iso()`; no secrets committed.

## Review Focus

1. A page the AI opens redirects (HTTP 30x or JS) to `http://169.254.169.254/` or `http://127.0.0.1:5432/` → request aborted, `browser.blocked` recorded, nothing rendered from it (Task 3/4).
2. An allowed public domain whose DNS resolves to a private address (DNS rebinding) → blocked (Task 3).
3. The session ends (host `_finish`, staff end, scheduler end) while an action runs → browser process killed, no orphan Chromium (Task 4/5).
4. Report requested twice or by two staff at once → one report row; usage events for the session counted once (Task 1/6).
5. A guest of session A requests a shot id of session B → 404 (Task 5).

---

### Task 1: Usage ledger

**Files:** Create `app/modules/usage/{__init__,models,service,routes,schemas,rates}.py`, migration `0023_p10_usage_ledger.py`; modify `app/api.py`, `app/core/permissions.py` (`usage.read`: owner, admin, sales_manager); Test `tests/integration/test_usage_ledger.py`.

**Interfaces — Produces:** `usage.record(db, tenant_id, feature, provider, mode, unit, quantity, idempotency_key, source_ref=None, metadata=None, now=None) -> UsageEvent` (returns the existing row on a repeated key, never a second row); `rates.RATE_CARD_VERSION = "prototype-2026.12"`, `rates.price(feature, quantity) -> (estimated_cost_minor, customer_charge_minor)`; `GET /api/v1/usage/events?feature=&source_ref=&limit=` (tenant-scoped, newest first). Features: `demo.session` (session), `meeting.participant_minutes` (minute), `ai.answer` (answer), `browser.action` (action).

- [ ] Write tests: repeated idempotency key → one row and same id; concurrent record with the same key from two threads → one row; cost from rate card; other tenant sees nothing; `sales_member` gets 403; rows cannot be updated (service has no update; DB trigger not required — document "append-only by API").
- [ ] Run → FAIL; implement (insert … ON CONFLICT DO NOTHING on `(tenant_id, idempotency_key)` then select); run → PASS; commit.

### Task 2: Sample product app

**Files:** Create `app/sample_product/{__init__,__main__,app.py,data.py}`; Makefile `dev-sample`; Test `tests/unit/test_sample_product.py`.

**Interfaces — Produces:** ASGI app `sample_product.app.app`, run by `python -m app.sample_product` on `SAMPLE_PRODUCT_PORT` (8300). Pages (server-rendered HTML, synthetic "Northstar Ops" data, in-memory state reset on start): `/` dashboard (KPIs), `/approvals` table (5 synthetic requests), `/approvals/{id}` detail with an "Approve" button that marks it approved (in memory) and shows "Approved", `/search?q=` filter. Stable `data-demo` attributes on interactive elements.

- [ ] Tests (TestClient): pages render synthetic names only; approve flow changes state; search filters; `/` contains no external URLs.
- [ ] Implement; PASS; commit.

### Task 3: Action registry, egress guard and Demo Studio validation

**Files:** Create `app/modules/meeting/browser_policy.py`; modify `app/modules/demos/schemas.py` (step `config.actions`), `validation.py`, `app/core/config.py` (`demo_sandbox_origins: list[str]`, `browser_action_timeout_ms=10000`); Test `tests/unit/test_browser_policy.py`, `tests/integration/test_demo_actions_validation.py`.

**Interfaces — Produces:** `Action` (pydantic, discriminated by `type`: `open{url}`, `click{target, label}`, `fill{target, value, label}`, `inspect{target, label}`; `target` is a CSS selector ≤ 200 chars); `browser_policy.check_url(url, allowed_domains, sandbox_origins, resolve=socket.getaddrinfo) -> Verdict(allowed: bool, reason: str)`; `validation` problems `ACTION_URL_NOT_ALLOWED`, `TOO_MANY_ACTIONS`, `FILL_NOT_READ_ONLY`.

- [ ] Tests: sandbox origin allowed; allowed public domain with public IP allowed; same domain resolving to 10.0.0.1 / 127.0.0.1 / 169.254.169.254 / ::1 / fc00:: blocked; non-allowed domain, `file:`, `javascript:`, `data:` blocked; IP literal hosts blocked unless sandbox; publish rejects a step whose `open` URL is not allowed and > 10 actions.
- [ ] Implement; PASS; commit.

### Task 4: Isolated browser session

**Files:** Create `app/modules/meeting/browser.py`, model `DemoShot` (+ migration `0024_p10_shots_reports_tasks.py`, shared with Tasks 6), `uv add playwright`; Test `tests/integration/test_browser_session.py` (starts the sample app with uvicorn in a thread on a free port; skips if Chromium is not installed).

**Interfaces — Produces:** `BrowserSession(allowed_domains, sandbox_origins, on_blocked: Callable[[str, str], None])` with `async start()`, `async run(action) -> bytes` (PNG screenshot after the action; raises `ActionFailed(reason)`), `async close()` (kills the browser; idempotent). `BrowserLike` protocol + `FakeBrowser` for engine tests.

- [ ] Tests: open+click+fill+inspect against the sample app produce 4 PNGs and the page shows "Approved"; a page that redirects to 169.254.169.254 and one that fetches `http://127.0.0.1:5432` → blocked callback called, action reports blocked; child process env has no `DATABASE_URL`; after `close()` no Chromium child processes remain.
- [ ] Implement (Playwright `chromium.launch(env=…, args=[…])`, `new_context(accept_downloads=False, service_workers="block")`, `context.route("**/*", guard)`, popup → close); PASS; commit.

### Task 5: Host drives the browser; synchronised view

**Files:** Modify `meeting/host.py` (step actions), `meeting/host_worker.py` (browser factory, close on exit), `meeting/public_routes.py` + `routes.py` (shot endpoints), web `features/meeting/{types,roomMessages,Room}.tsx`; Tests `tests/integration/test_host_browser.py`, vitest for the `browser` stage message.

**Interfaces — Consumes:** Task 4 `BrowserSession`, Task 1 `usage.record`. **Produces:** stage payload `{type:"stage", kind:"browser", index, total, title, caption, shot_id}`; events `browser.action` (`{action, label, shot_id}`), `browser.failed`, `browser.blocked`; `GET /public/demo-room/shots/{id}` (participant token) and `GET /demo-sessions/{id}/shots/{shot_id}` (demo.read).

- [ ] Tests (FakeBrowser): a step with 3 actions publishes 3 browser stage messages in order with captions "Maya opened Approvals", …, each with a stored shot and a `browser.action` usage event; takeover mid-step stops further actions; an `ActionFailed` publishes the step text fallback, records `browser.failed`, closes the browser and the demo continues; shot of another session → 404 for guest; `_finish` closes the browser.
- [ ] Implement; PASS; commit.

### Task 6: Report, CRM approval, follow-up tasks

**Files:** Create `app/modules/demos/reports.py`, `report_routes.py`, models `DemoReport`, `FollowUpTask` (crm), schemas; usage at session end (`demo.session`, `meeting.participant_minutes`) and per answer (`ai.answer`); Test `tests/integration/test_demo_report.py`.

**Interfaces — Produces:** `reports.build(db, session) -> DemoReport` (idempotent, unique per session; only for terminal sessions); `GET /demo-sessions/{id}/report` (demo.read; builds on first request); `PATCH /demo-sessions/{id}/report` (`{outcome?, summary?, follow_up_due?}` demo.schedule; stores `edited_json`, `edited_by`, `edited_at`); `POST /demo-sessions/{id}/report/approve-crm` (lead.write; writes `Activity` "demo.completed" on the booked lead with summary and a `FollowUpTask` (title, due_at, lead_id, source ref); 409 if already approved or no lead); `GET /leads/{id}/tasks`.

Report JSON: `status, date, duration_minutes, participants{joined, attendees, observers}, sections[{index,title,shown_at,seconds}], browser_actions[], questions[{text, answer, sources, abstained, for_presenter}], unanswered[], topics[], objections[], outcome ("interested"|"follow_up"|"not_qualified"|"unknown"), issues[], usage{events, estimated_cost_minor, currency, provider_modes}, crm{suggested_activity, suggested_task{title, due_at}, approved}`. Topics = knowledge source titles cited + step titles shown; objections = questions matching a fixed phrase list (price/cost/expensive, security, integrat, contract, competitor); outcome rule: abstained-heavy or no attendee → unknown; ≥1 question and session completed → follow_up; owner may correct.

- [ ] Tests: no-show session report says 0 joined and outcome unknown; completed session with 2 answers, 1 abstention, 3 browser actions → sections, unanswered, objections ("How much…"), usage totals; building twice → one row; owner correction kept beside generated; approve-crm creates one activity + one task, second call 409; other tenant 404; usage events for the session are exactly once.
- [ ] Implement; PASS; commit.

### Task 7: Web — Studio actions editor, room stage, report page, lead tasks

**Files:** `features/demos/DemoEditor.tsx` (per-step "Browser actions" list: type select, target, label, value/url, add/remove, ≤10), `features/demos/SessionDetail.tsx` (link "Open report" once ended), new `app/(workspace)/demo-sessions/[id]/report/page.tsx` + `features/demos/ReportView.tsx`, lead detail tasks list, `features/meeting/Room.tsx` browser stage (shot image + caption, aria-live caption); vitest for report formatting (`outcomeText`, `costText`, `durationText`).

- [ ] Vitest first (formatting, browser stage parse); implement; typecheck/lint; commit.

### Task 8: Seed, E2E, docs

**Files:** seed demo with a browser step (open dashboard, open Approvals, click a request, click Approve, inspect status); `playwright.config.ts` (sample app on :8310 as webServer, `DEMO_SANDBOX_ORIGINS` for API + host worker); `e2e/browser-demo.spec.ts`; README P10 row + `make dev-sample`; Makefile `setup` installs Playwright Chromium for Python (`uv run playwright install chromium`).

- [ ] E2E: owner builds a demo with a 4-action browser step against the sample app, schedules, a guest joins, the guest stage shows ≥3 browser captions and screenshots; staff ends the session; report shows 1 attendee, the sections, the Q&A and usage with `LOCAL`; owner sets outcome "Interested", approves CRM; lead page shows the activity and the follow-up task.
- [ ] `make lint`, pytest, vitest, `make e2e` (stop web :3001 first); commit.
