# Stage A — Local Investor Prototype: Build Design

Date: 2026-12-11
Source spec: `AI_Sales_Workforce_Master_Compendium.pdf` (text copy: `docs/reference/compendium.txt`).
The PDF is the authority. This document records only the decisions made on top of it and how we will execute.

## Intent and why

Build **Stage A** of the AI Sales Workforce: a credible, functioning local application that demonstrates a complete
governed sales cycle (business setup → knowledge → leads → qualification → CRM → governed outreach → scheduling →
AI-hosted demo → report/follow-up/usage) for investors. It must be resettable, repeatable and honest about what is
real versus simulated (`LOCAL_REAL`, `SANDBOX_REAL`, `SIMULATED`, `PLANNED`, `DISABLED`).

## Goals

- Implement sprints **P0 → P11 in order**, exactly as listed in the PDF's "Stage A Sprint Backlog" (story IDs P0-01 … P11-08).
- A sprint is done only when its PDF sprint-exit / acceptance criteria pass with test evidence.
- Follow the PDF's codebase architecture: monorepo, `apps/web` (Next.js + strict TS), `services/api` (FastAPI modular
  monolith, `app/modules/<domain>/{routes,schemas,models,repository,service,policies,events}.py`), Alembic migrations,
  `/api/v1` routes, `tenant_id` on tenant-owned rows, events named `domain.subject.action.v1`.
- Requirement/story IDs referenced in commits and tests.

## Non-goals (Stage A, per PDF)

Multi-region/HA deployment, public self-service onboarding, real WhatsApp/SMS/LinkedIn/telephony, paid lead data,
external CRM sync, paid avatars, production payments, LinkedIn scraping. These are simulators with visible labels.

## Anti-goals

- Anything that looks live but is simulated without a label.
- Skipping a sprint's acceptance tests to move faster.
- Creating empty placeholder modules ahead of their sprint (PDF: "create a directory when its first task starts").
- Spending money: tooling target ₹0; external LLM/API usage is off by default (deterministic provider mode).

## Constraints (found on this machine)

- Apple M4, 16 GB RAM, macOS. Git, Node 26, Python 3.14, uv, Homebrew present.
- **No Docker installed; disk ~8.6 GB free.** Decision below.

## Approaches considered

1. **Sprint-by-sprint, in PDF order (chosen by user).** Each layer complete and tested before the next. Investor-visible demo arrives late (P8–P10).
2. Thin end-to-end slice first, then deepen. Faster demo, some rework. Not chosen.
3. Demo Studio only on seeded data. Fastest wow, violates honesty principle. Not chosen.

## Decisions

| # | Decision | Who |
|---|----------|-----|
| D1 | Sequential P0→P11 per PDF | User |
| D2 | **Homebrew instead of Docker for now**: `postgresql@18` + `pgvector` (native /opt/homebrew; see ADR-0001 amendment), `mailpit` as local services. `docker-compose.yml` still written (PDF P0 item) but not required to run. Revisit Docker before P10 (browser worker isolation). Recorded as ADR-0001 in repo. | User |
| D3 | Python managed with **uv**; pin Python **3.12** (`.python-version`) for library compatibility rather than system 3.14. | Claude |
| D4 | Node: use installed Node with **npm** (PDF runbook uses `npm ci`). `.nvmrc` pins current LTS major. | Claude |
| D5 | Tooling: Ruff + **mypy** (pinned), pytest + coverage; ESLint, Prettier, `tsc --noEmit`, Vitest; Playwright added when first needed. | Claude |
| D6 | SQLAlchemy 2.x (async not required; sync with psycopg 3) + Alembic; Pydantic v2 + pydantic-settings. | Claude |
| D7 | Tests run against a separate local Postgres database (`aisw_test`), not mocks, for integration tests. | Claude |
| D8 | Local Git only (no remote) until user adds one; branch protection item P0-01 noted as N/A-local. | Claude |
| D9 | Prototype auth (P1): simple local email+password session/JWT, clearly marked prototype-only. | Claude (PDF says "local prototype authentication; mark it prototype-only") |
| D10 | LLM: deterministic provider adapter by default; optional Claude API adapter behind a flag with a budget cap of 0 until user sets one. | Claude (PDF A-003) |
| D12 | P0 exit gate without Docker: Homebrew Postgres + Makefile (`make setup/dev/test/reset`) is the accepted equivalent of "docker compose up". `docker-compose.yml` is written but marked UNVERIFIED in README until Docker exists. | Claude |
| D13 | "Fresh clone" means macOS (this machine) for Stage A; `scripts/dev.ps1` / Windows support deferred. | Claude |
| D14 | P9 meeting transport (LAN vs LiveKit Cloud + tunnel) decided in the P9 plan, with the user, against the ₹0 budget. | Deferred |
| D15 | The canonical Markdown pack, `openapi.yaml`, JSON Schemas and `001_core_schema_starter.sql` are **not available**. The PDF is the sole authority. We author `contracts/openapi/openapi.yaml` (exported from FastAPI, committed, drift-checked), JSON Schemas and Alembic migrations ourselves, sprint by sprint, from the PDF's data model / data dictionary / API sections. | User (no pack) + Claude (approach) |
| D11 | Seed businesses: Northstar Flow (SaaS) and BrightPath Academy (education), as PDF. | PDF |

## Execution

- Each sprint gets its own implementation plan (`docs/superpowers/plans/`), written just before the sprint starts,
  derived from the PDF backlog + acceptance criteria for that sprint.
- First plan: **Sprint P0 — Foundation** (P0-01…P0-08): repo, web app, API with settings validation, Postgres
  (Homebrew) + Alembic baseline, `/health` + `/ready` + smoke tests, structured logs + correlation ID,
  README/Makefile with setup/teardown/reset/test commands. Exit: fresh clone starts with documented commands;
  health/readiness pass; data persists across restart; no secrets committed.
- After each sprint: report acceptance results to the user before starting the next.

## Left to the builder

File-level layout inside the PDF's tree, library minor versions, UI styling (clean, accessible, no brand), test
fixture design, Makefile target names beyond setup/dev/test/reset/lint.
