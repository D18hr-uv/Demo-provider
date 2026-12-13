# Sprint P11 — Investor Readiness Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The Stage A prototype can be shown to an investor honestly and repeatably: a usage/cost dashboard with the rate card, demo and sales-funnel analytics whose every number states its definition, a capability truth matrix shown in the product and the docs, an end-to-end test that walks the 10-minute investor script, a reset/seed/run cycle that passes three times in a row, a cross-tenant and auth regression sweep over every route, an accessibility/responsive pass, and an evidence pack (architecture, roadmap, limitations, test summary, E2E video).

**Architecture:** An `analytics` module reads existing source tables only (leads, stages, messages, bookings, demo sessions/events/reports, usage events) and returns metrics as `{key, label, value, numerator, denominator, definition, period, timezone, source, freshness, excluded, kind: observed|estimated}`. The `usage` module gains a summary and the rate-card endpoint. A code registry `app/core/capabilities.py` is the single source for F-001..F-028 readiness labels; an API serves it, the web shows it (status page and badges), and a generator writes `docs/investor/capability-matrix.md` (a test fails if the doc is stale). Investor docs live under `docs/investor/`; `scripts/investor-run.sh` runs reset → seed → E2E three times and writes a summary; `scripts/evidence-pack.sh` collects the evidence with the commit SHA.

**Tech Stack:** FastAPI, SQLAlchemy 2, Next.js 16 / React 19, Playwright (E2E, video), `@axe-core/playwright` (accessibility checks).

**Spec:** `docs/reference/compendium.txt` — P11 tasks/acceptance (~5132), Sprint P11 P11-01..08 (~5312), prototype exit criteria (~5153), feature readiness labels (~1540), capability table F-001..F-028 (~1500–1530), chart/analytics requirements (~3539), workspace overview wireframe (~3548), FR-AN-001/002, FR-BILL-001..003, API billing/analytics (~3141), investor checklist/script/evidence pack/truthfulness/failure fallback (~6980–7065), risk register (~7062).

## Global Constraints

- Every metric carries numerator, denominator (or null), period, timezone (`UTC`), source tables, freshness (`computed_at`), excluded states and `observed` vs `estimated`. Revenue outcomes are never inferred from activity counts. Cost figures say "prototype rate card estimate, not invoice-reconciled".
- Seeded/synthetic data is labelled as such wherever a metric or KPI is shown ("synthetic seed data" badge when the tenant was created by the seed).
- Readiness labels exactly: `LOCAL_REAL`, `SANDBOX_REAL`, `LIVE_PRODUCTION`, `SIMULATED`, `PLANNED`, `DISABLED`; nothing is labelled beyond what the code does.
- Investor materials never claim production scale, uptime, certification, commercial deployment or customer evidence that does not exist; founder-only inputs (use of funds, budget, interviews) are marked "founder to supply", never invented.
- All analytics and usage endpoints are tenant-scoped and need `analytics.read` / `usage.read`.
- No new paid services; spending stays ₹0. No secrets committed.

## Review Focus

1. A metric whose denominator is 0 (new tenant, empty period) → value `null` with "no data in period", never a division error or a fake 0 % (Task 2).
2. Tenant A's analytics/usage/capability calls never count tenant B rows, including leads/sessions with the same names (Task 2/5).
3. The investor run executed three times in a row from a reset leaves no residue that changes the next run (duplicate seed rows, stale sessions, leftover Chromium/ports) (Task 4).
4. A route added later without a tenant check or auth guard is caught by the regression sweep, not just today's routes (Task 5).
5. Keyboard-only and 390 px-wide use of the guest room, booking page and report page: everything reachable, nothing cut off (Task 6).

---

### Task 1: Usage summary, rate card and cost dashboard (P11-01)

**Files:** Modify `app/modules/usage/{service,routes}.py`; Create `apps/web/src/features/usage/{usage.ts,usage.test.ts,UsageDashboard.tsx}`, page `app/(workspace)/usage/page.tsx`, nav link; Test `tests/integration/test_usage_summary.py`.

**Interfaces — Produces:** `GET /api/v1/usage/summary?from=&to=` → `{period:{from,to,timezone}, currency, rate_card_version, rows:[{feature, unit, provider, mode, quantity, estimated_cost_minor, customer_charge_minor}], totals:{estimated_cost_minor, customer_charge_minor}, cost_basis:"prototype rate card estimate, not invoice-reconciled", computed_at}`; `GET /api/v1/usage/rate-card` → `{version, currency, rates:[{feature, unit, cost_minor, charge_minor}]}`. Default period: current UTC calendar month.

- [ ] Tests: summary sums only the tenant's events within the period (an event of another tenant and one outside the period are excluded); groups by feature+provider+mode; rate card lists every `RATES` row; `usage.read` required (sales_member 403); `from > to` → 422.
- [ ] Implement; web page shows period picker, rows, totals, rate card, the cost-basis sentence and each row's mode badge. vitest for money formatting/period defaults.

### Task 2: Funnel and demo analytics with definitions (P11-02)

**Files:** Create `app/modules/analytics/{__init__,metrics,routes}.py`, `app/core/permissions.py` (`analytics.read`: owner, admin, sales_manager, analyst); web `features/analytics/{analytics.ts,analytics.test.ts,MetricCard.tsx,AnalyticsView.tsx}`, page `app/(workspace)/analytics/page.tsx`; dashboard KPIs; Test `tests/integration/test_analytics.py`.

**Interfaces — Produces:** `Metric` dict as in Architecture. `GET /api/v1/analytics/sales-funnel?from=&to=` → `{category:"funnel", metrics:[...]}`: leads created; leads at or past Qualified / Contacted / Meeting (current-stage snapshot, Lost and Nurture excluded); leads with an outbound message; leads with an inbound reply; demos booked (confirmed bookings). `GET /api/v1/analytics/demos` → sessions scheduled/completed/no-show/cancelled/failed, completion rate (completed ÷ (completed+no_show+failed)), median duration, AI answers given vs abstained (from `answer.given`/`answer.abstained` events), report outcomes (generated vs owner-corrected counted separately). `GET /api/v1/analytics/overview` → the four dashboard KPIs (Leads, Qualified, Meetings, Demo completion) each with definition + link path.

- [ ] Tests: exact counts on a fixture with two tenants; empty period → value null, `note:"no data in period"`; each metric has every definition field; percentages carry numerator and denominator; `kind` is `observed` for counts and `estimated` for nothing in this task.
- [ ] Implement; MetricCard renders value, definition popover (numerator/denominator/period/source/excluded/freshness), "synthetic seed data" badge when `tenant.is_seed`. Dashboard shows the overview KPIs, provider modes and a link to usage. Categories shown separately (activity, engagement, funnel, outcome, cost — FR-AN-001).

### Task 3: Capability truth matrix and status badges (P11-07)

**Files:** Create `app/core/capabilities.py`, route `GET /api/v1/capabilities` (any signed-in member), `scripts/gen_capability_matrix.py`, `docs/investor/capability-matrix.md` (generated), web `features/status/{StatusView.tsx}` + page `app/(workspace)/status/page.tsx`, a `ModeBadge` used by usage/analytics/channels; Test `tests/unit/test_capabilities.py`.

**Interfaces — Produces:** `CAPABILITIES: tuple[Capability, ...]` with `id` (F-001..F-028 from the spec table), `name`, `status` (one label), `evidence` (test file or doc path that proves it), `limitation`. `GET /api/v1/capabilities` → those plus `environment:{api, database, mailpit, livekit, sample_product}` reachability (each `up|down|not_configured`, checked with a 1 s timeout).

- [ ] Tests: every spec F-id present exactly once; status in the six labels; every `evidence` path exists in the repo; channel capabilities match `adapters.channels.CHANNEL_MODES`; the committed doc equals the generator's output.
- [ ] Implement; status page lists the matrix with badges and the environment row; README links it.

### Task 4: Investor script E2E, reset and three-run repeatability (P11-04, P11-05)

**Files:** Create `apps/web/e2e/investor.spec.ts` (Playwright project `investor`, video on), `docs/investor/script.md`, `docs/investor/runbook.md` (setup, reset, pre-demo checklist, remote guest setup, failure fallback), `scripts/investor-run.sh`, Makefile `investor-run`; Test: the spec itself + `tests/integration/test_seed_repeat.py`.

- [ ] `test_seed_repeat`: seed twice into a clean DB → identical row counts per table; reset+seed → same counts as first seed.
- [ ] `investor.spec.ts` walks the script minutes 0–9 on the seeded data with assertions: two business profiles; a cited answer and an abstention; lead evidence + score breakdown; a governance denial with reason and an approval record; email to Mailpit read back from the Mailpit API with a reply recorded; channels shown as SIMULATED; Demo Studio link → guest joins in a second browser context → disclosure → browser screenshot → grounded answer → takeover button visible; end → report → approve CRM; usage dashboard and capability page.
- [ ] `scripts/investor-run.sh N` (default 3): for each run reset the E2E database, run seed checks and the investor spec, stop on the first failure, write `docs/investor/evidence/run-summary.md` (commit SHA, date, each run's result/duration). Runs only against the test database and test ports.
- [ ] Remote guest: runbook documents LAN (`LIVEKIT_BIND=0.0.0.0`) and tunnel setup with the conditions under which it works; it states what was verified and what was not.

### Task 5: Security, privacy and tenant regression sweep (P11-06)

**Files:** Create `tests/integration/test_route_sweep.py`, `tests/integration/test_privacy_regression.py`.

- [ ] Route sweep: enumerate `app.routes` under `/api/v1`; every non-public route without a session → 401; with a tenant-B member, every route with a tenant-A resource id in its path → 404 (or 403), never 200; a list of known public routes is explicit, so a new unguarded route fails the test.
- [ ] Privacy regression: seeded secrets never appear in API responses or logs (`.env` values, LiveKit secret, password hashes); participant token for session A cannot read session B (shots, room, messages); analytics/usage/capabilities never return another tenant's rows.
- [ ] Fix whatever the sweep finds (each with its failing test first).

### Task 6: Accessibility, responsive and states pass (P11-03)

**Files:** Add `@axe-core/playwright` (dev dependency); Create `apps/web/e2e/a11y.spec.ts`; modify pages it flags.

- [ ] `a11y.spec.ts`: axe on login, dashboard, leads, lead detail, demo studio, booking page, guest room, report, usage, analytics, status — no `serious`/`critical` violations; at 390×844: guest room, booking page and report have no horizontal scroll and the main action is visible; keyboard: booking and join flows completable with Tab/Enter.
- [ ] Every new page has loading, empty, error and partial states (vitest for the state helpers).

### Task 7: Evidence pack and investor documents (P11-08)

**Files:** Create `docs/investor/{architecture.md, roadmap.md, limitations.md, evidence-pack.md}`, `scripts/evidence-pack.sh`, Makefile `evidence`; README P11 row + links.

- [ ] `architecture.md`: module map from the code (mermaid diagram), data flow of the demo, provider adapters and their modes. `roadmap.md`: Stage B work from the spec's production targets and release trains; use of funds, budget and customer evidence marked "founder to supply". `limitations.md`: known limitations + the spec risk register rows relevant to Stage A, plus every deferred minor from P0–P11 ledgers that is still open.
- [ ] `scripts/evidence-pack.sh` → `docs/investor/evidence/<sha>/`: commit SHA, test summary (pytest, vitest, E2E counts), the investor run summary, the investor E2E video, the capability matrix; never copies `.env` or secrets (runs `check-secrets.sh` on the output).
- [ ] Demo video = the investor E2E recording; the runbook says a narrated recording is the founder's to make.
