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
| P7–P11 | Local communications → … → investor readiness | planned |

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
make worker     # optional terminal 3: background worker (agent runs + knowledge jobs); recovers work after a crash
```

The API also processes queued work right after each request, so the demo works without `make worker`;
the worker is what picks work back up if a process died mid-run.

Sign-in is **prototype-only** (local email + password). Production identity (OIDC/MFA) is a Stage B item.

| Service | URL |
|---------|-----|
| Web | http://localhost:3000 |
| API | http://localhost:8000 · `/health` · `/ready` · `/docs` |
| PostgreSQL | localhost:5432 (local only) |
| Mailpit UI | http://localhost:8025 |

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
