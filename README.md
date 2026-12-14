# AI Sales Workforce

A configurable, multi-tenant AI sales workforce: businesses configure products, knowledge and agents; the
platform imports and qualifies leads, runs governed outreach, schedules and hosts AI product demos, and
reports outcomes, with human governance throughout.

**Status: Stage A, the local investor prototype.** It runs on one machine and is not production hosted.
The spec is `AI_Sales_Workforce_Master_Compendium.pdf` (searchable text: `docs/reference/compendium.txt`).
Build design: `docs/superpowers/specs/2026-12-11-stage-a-prototype-design.md`.

| Sprint | Scope | State |
|--------|-------|-------|
| P0 | Foundation: repo, web, API, DB, health/readiness, logs | done |
| P1 | Prototype sign-in, tenants/workspaces, business profiles, demo seed | done |
| P2 | Products, dated prices, claims, agents with versions, tool grants, policy decisions | done |
| P3 | Knowledge: upload, isolated parsing, chunks, hybrid search with citations, abstention, versions, delete | done |
| P4 | Leads & CRM: CSV import (mapping, dry-run, duplicate review, idempotent commit, undo), lead list/detail, timeline, pipeline | done |
| P5 | Research & qualification: research evidence (CRM record + SIMULATED prepared evidence), versioned ICP with hard exclusions, deterministic explainable score, human override, evaluation set (`make eval`) | done |
| P6 | Agents & governance: durable Postgres task queue (leases, retries), deterministic agent runs with a step timeline, every tool call policy-checked, approvals bound to the exact payload (hash + 24 h expiry, edit and resubmit), pause/resume/cancel, tenant emergency stop, crash-safe worker (`make worker`). Email/meeting tools are SIMULATED | done |
| P7 | Local communications: conversations inbox, email composer with preview, policy-checked sends delivered to the **Mailpit** test inbox (LOCAL; queued → sent → delivered), signed inbound replies (deduplicated, never matched across tenants) that update the thread and CRM timeline, opt-out/suppression that cancels queued sends and blocks future ones, website chat widget (AI disclosure, privacy notice, cited answers or abstain, handoff to a person, abuse limits, 30-day retention), WhatsApp/SMS/LinkedIn/voice as labelled SIMULATED adapters. Agent `email.send` is now LOCAL | done |
| P8 | Demo Studio and scheduling: reusable demos (host agent, approved knowledge, flow, files, allowed websites, access and recording rules) with autosaved drafts, preview, and immutable published versions; weekly availability in the business timezone (DST-safe, stored in UTC); public booking pages with double-booking protection, idempotent bookings, confirmation/reschedule/cancel/reminder emails in Mailpit; group sessions with limited, revocable, hashed join links; public join page with AI disclosure, recording and privacy notice, and a lobby. Session lifecycle runs in the worker (lobby opens, no-show, host unavailable). The live room is PLANNED until P9 | done |
| P9 | Meeting room and AI host: a real WebRTC room on this computer (LiveKit, `LOCAL_REAL`) with camera/microphone check, participant tiles and chat; an AI host worker joins as a data-only participant, posts the AI notice, steps through the published flow and answers guest questions from approved knowledge with sources (text only — voice is `DISABLED` by a budget flag). Staff watch as observers or join as co-host, take over (the AI stops at once), hand back, or end the demo. If the host cannot join, guests get the static presentation | done |
| P10 | Browser demo and report: in a demo step the AI host opens, clicks, types into and points at a local sample product (synthetic data) in an isolated browser — only allowed sites, every request and redirect checked, internal addresses blocked, no credentials in the browser — and guests see a captioned screenshot after each action (not live video). A failed action falls back to the step text. After the demo a report shows attendance, steps, browser actions, questions and answers, open points, objections and usage with an estimated prototype charge (INR rate card, nothing billed); the owner corrects it and approves it into the lead's timeline with a follow-up task | done |
| P11 | Investor readiness: usage and cost dashboard with the prototype rate card; funnel and demo analytics where every number states how it is counted; a capability truth matrix (in the app and `docs/investor/`) and live environment status; the 10-minute investor script as one end-to-end test that passes three times in a row from clean resets; a sweep of every API route for missing sign-in and cross-tenant access; accessibility, phone-width and keyboard checks; runbook, architecture, roadmap, limitations and an evidence pack | done |

## Capability modes

Every capability shows one of: `LOCAL_REAL`, `SANDBOX_REAL`, `SIMULATED`, `LIVE_PRODUCTION`, `PLANNED`, `DISABLED`.
A capability is not "live" because a UI exists.

## Prerequisites (macOS, Apple Silicon)

- Native Homebrew at `/opt/homebrew` (see `docs/adr/0001-homebrew-local-services.md`)
- uv and Node.js (see `.nvmrc`). `make setup` installs PostgreSQL 18 + pgvector and Mailpit, and Python 3.12 via uv.

## Quick start

```bash
make setup      # idempotent: installs deps, starts Postgres + Mailpit, creates DBs, migrates
make dev-api    # terminal 1 → http://localhost:8000  (docs: /docs)
make dev-web    # terminal 2 → http://localhost:3000  (WEB_PORT=3001 make dev-web if 3000 is taken)
make seed       # demo data: sign in as founder@example.test / local-demo-password (LOCAL ONLY)
make worker     # optional terminal 3: background worker (agent runs, outbound email, knowledge jobs, chat retention); recovers work after a crash
make dev-livekit  # terminal 4: the meeting room server on ws://127.0.0.1:7880 (dev keys, this computer only)
make dev-host     # terminal 5: the AI host worker that joins demo rooms
make dev-sample   # terminal 6: the sample product the AI host demos on http://127.0.0.1:8300
```

The API also processes queued work right after each request, so the demo works without `make worker`;
the worker is what picks work back up if a process died mid-run.

**Email (P7):** every email the app sends goes to Mailpit on this computer — open http://localhost:8025
to read it. Nothing reaches a real inbox. On a conversation, "Simulate a prospect reply" feeds a reply
through the same signed webhook (`POST /api/v1/webhooks/local-email`) a real provider would call; reply
"STOP" to see an opt-out block every further send. Each demo business has its website chat turned on:
open the business page and use "Open the chat widget".

**Demos (P8):** open **Demo Studio**. Each demo workspace has a published demo and a booking link: open the
link in a private window, book a time, and read the confirmation in Mailpit. Its join link shows the AI
notice and puts the guest in a lobby. Change bookable hours under Demo Studio → Availability.

**Meeting room (P9):** with `make dev-livekit` and `make dev-host` running, schedule a session that starts
in a few minutes (Demo Studio → a demo → Share → "Schedule a group session"), open its join link in two private windows and enter
the room once the lobby opens. The AI host joins, shows the AI notice and steps, and answers questions
typed in the chat. From the session page, "Watch as observer" or "Join as co-host" (take over / hand
back / end). Without LiveKit running, guests see the static presentation instead. LiveKit listens on
127.0.0.1 only; to test from another device on your network run `LIVEKIT_BIND=0.0.0.0 make dev-livekit`
and set `LIVEKIT_URL=ws://<this-mac-ip>:7880` in `.env` (dev keys — never on an untrusted network).
Moving to LiveKit Cloud is a settings change: `LIVEKIT_URL`, `LIVEKIT_API_URL`, `LIVEKIT_API_KEY`,
`LIVEKIT_API_SECRET`.

**Browser demo and report (P10):** with `make dev-sample` running too, the seeded Northstar Flow demo
has an "Approve a request" step: the AI host opens the sample product, approves AP-1001 and points at
the new status, and guests see a screenshot with a caption after each action. Add your own actions in
Demo Studio → Flow → a section step → "Browser actions" (open, click, type into, point at; at most 10;
only the sample product or the demo's allowed websites). When the session ends, the session page links
to its report: correct the outcome, then "Add to the lead's timeline" creates the activity and a
follow-up task on the booked lead. Usage per session is under `GET /api/v1/usage/events`.

**Investor readiness (P11):** **Analytics** (funnel and demo metrics; open "How this is counted" on
any number), **Usage** (usage by feature with the prototype rate card) and **Status** (what is real,
simulated or planned, and which local services are running) are in the top bar; the dashboard shows
this month's KPIs. Seeded workspaces are labelled synthetic. For an investor demo follow
`docs/investor/runbook.md` and `docs/investor/script.md`. `make investor-run` runs the whole
investor script three times from clean resets of the test database; `make evidence` collects the
evidence pack for the current commit. Architecture, roadmap, limitations and the capability matrix
are in `docs/investor/` (`make capability-matrix` regenerates the matrix).

Sign-in is **prototype-only** (local email + password). Production identity (OIDC/MFA) is a Stage B item.

| Service | URL |
|---------|-----|
| Web | http://localhost:3000 |
| API | http://localhost:8000 · `/health` · `/ready` · `/docs` |
| PostgreSQL | localhost:5432 (local only) |
| Mailpit UI | http://localhost:8025 |
| LiveKit (meeting room) | ws://127.0.0.1:7880 (local only) |

## Commands

`make test` · `make e2e` (browser tests) · `make lint` · `make format` · `make migrate` · `make reset` / `make reset-demo` (destroy local dev data; refuse unless APP_ENV=local and DB=aisw_dev) · `make seed` ·
`make teardown` (stops services, keeps data) · `make check-secrets` · `make help`

## Docker

`docker-compose.yml` is provided for machines with a Docker runtime but is **UNVERIFIED** on the
development machine (ADR-0001). It will be verified before Sprint P10.

## Layout

```
apps/web/          Next.js + TypeScript (strict) web app
services/api/      FastAPI modular monolith, Alembic migrations, tests
scripts/           db-setup, check-secrets
docs/              ADRs, design, plans, spec reference
```

## API conventions

Success: `{"data": …, "meta": {"request_id": "<uuid>"}}`. Error:
`{"error": {"code", "message", "details": []}, "meta": {"request_id"}}`. Every response carries `X-Request-ID`.
Business routes live under `/api/v1`.
