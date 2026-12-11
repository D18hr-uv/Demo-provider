# Sprint P1 — Tenant and Business Setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Users can register/sign in (prototype-only auth), create tenants (each with a default workspace and owner membership), and create/edit/list business profiles, with strict tenant isolation, two seeded sample businesses, and web pages for all of it.

**Architecture:** New backend modules `identity`, `tenants`, `businesses` under `services/api/app/modules/` (PDF module shape: routes/schemas/models/repository/service). Request pipeline per PDF: request ID → authenticate session cookie → resolve tenant from `X-Tenant-ID` **validated against membership** → authorise by role permission → validate → service. Web uses Next.js rewrites so `/api/v1/*` is same-origin.

**Tech Stack:** as P0, plus `argon2-cffi` (password hashing), `email-validator`; Playwright (`@playwright/test`) for the web E2E.

**Spec:** `docs/superpowers/specs/2026-12-11-stage-a-prototype-design.md`; source `docs/reference/compendium.txt`: Sprint P1 (P1-01…P1-07), FR-TEN-001..005, FR-IAM-001..003, FR-BIZ-001, roles table (§2 Roles and permissions), data model "Identity and tenancy" + business_profiles, API catalogue "Identity and tenant" + "Business", UX "Business setup", request processing order.

## Global Constraints

- All business routes under `/api/v1`; envelopes and error codes as P0 (`ok()`, `AppError`).
- IDs: UUID v4, server-generated, immutable (FR-TEN-001). Every tenant-owned table has `tenant_id uuid not null` FK → tenants, indexed.
- Tenant context comes from authenticated membership; the `X-Tenant-ID` header only *selects* among the caller's memberships (PDF: "never solely from an untrusted request header").
- Not a member / unknown tenant / resource in another tenant → **404 `NOT_FOUND`** (never 403; do not reveal cross-tenant existence). Member lacking permission → 403 `FORBIDDEN`. No/invalid/expired session → 401 `UNAUTHENTICATED`.
- Roles (PDF table): `owner`, `admin`, `sales_manager`, `sales_member`, `approver`, `analyst`. Permissions in P1: `tenant.read` (all), `tenant.update` (owner, admin), `business.read` (all), `business.write` (owner, admin).
- Auth is **prototype-only** (label it in UI and code): email+password, argon2id hash; opaque session token (32 bytes urlsafe) in cookie `aisw_session` (HttpOnly, SameSite=Lax, Path=/, Secure=false locally); only SHA-256 of the token stored; 7-day expiry; logout revokes.
- Email normalised: trimmed + lowercased → `email_norm` unique. Password min 10 chars. Login failure message identical for unknown email and wrong password: `INVALID_CREDENTIALS` 401.
- Business profile fields (FR-BIZ-001 + UX): `display_name` (req, 1–120), `legal_name` (opt, ≤200), `industry` (req, 1–80), `country` (req, ISO 3166-1 alpha-2, uppercase), `timezone` (req, valid IANA via `zoneinfo`), `language` (req, BCP-47-ish `^[a-z]{2,3}(-[A-Z]{2})?$`, default `en`), `website` (opt, http/https URL), `description` (opt, ≤2000), `sales_objective` (opt, ≤500), `sender_name` (opt), `sender_email` (opt, email), `status` (`draft`|`active`, default `draft`), `version` (int, starts 1, +1 on each PATCH).
- Tenant fields (FR-TEN-005): `name` (1–120), `status` (`active`), `region_code` (default `IN`), `default_timezone` (IANA, default `Asia/Kolkata`), `locale` (default `en-IN`), `jurisdiction` (default `IN`). A-008: India-first.
- Creating a tenant creates the owner membership and a default workspace "Main workspace" in one transaction.
- Seeds: tenants "Northstar Flow" (SaaS) and "BrightPath Academy" (education), one business each, owned by `founder@example.test` / password `local-demo-password` (local only). Idempotent.
- Web runs on 3000 or 3001 (user's own app uses 3000 on this machine).

## Review Focus

1. User of tenant A sends `X-Tenant-ID` of tenant B, or fetches `/businesses/{id_of_B}` with A's header → 404, nothing leaked. Task 3 & 4 tests.
2. Expired or revoked (logged-out) session cookie reused → 401. Task 2 test.
3. Duplicate registration with differently-cased email (`A@x.com` vs `a@x.com`) → 409 `EMAIL_TAKEN`. Task 2 test.
4. Invalid timezone (`Mars/Base`), lowercase/3-letter country, `javascript:` website → 422 with field names. Task 4 test.
5. Concurrent/duplicate seed run → no duplicate tenants. Task 5 (run seed twice, assert counts).

---

### Task 1: Test DB harness and identity/tenancy schema (P1-01)

**Files:**
- Create: `services/api/app/modules/__init__.py`, `app/modules/identity/{__init__,models}.py`, `app/modules/tenants/{__init__,models}.py`, `app/modules/businesses/{__init__,models}.py`, `app/db/models.py` (imports all module models so Alembic sees them), `migrations/versions/0002_identity_tenancy_business.py`
- Modify: `migrations/env.py` (import `app.db.models`), `tests/conftest.py` (add `db_engine`, `clean_db` truncating all app tables except `system_metadata` after each test that uses it)
- Test: `tests/integration/test_schema.py`

**Interfaces — tables (all `id uuid pk default gen_random_uuid()`, `created_at`, `updated_at timestamptz`):**
- `users(email_norm text unique not null, display_name text not null, password_hash text not null, status text not null default 'active')`
- `sessions(user_id fk users on delete cascade, token_hash text unique not null, expires_at timestamptz not null, revoked_at timestamptz null)`
- `tenants(name, status, region_code, default_timezone, locale, jurisdiction)`
- `memberships(tenant_id fk, user_id fk, role text check in roles, status text default 'active', unique(tenant_id,user_id))`
- `workspaces(tenant_id fk, name, settings_json jsonb default '{}', status)`
- `business_profiles(tenant_id fk, workspace_id fk, <fields above>, version int not null default 1)`; composite FK `(workspace_id, tenant_id)` → `workspaces(id, tenant_id)` (needs `unique(id, tenant_id)` on workspaces) so a business can never point at another tenant's workspace.
- SQLAlchemy models: `User`, `Session`, `Tenant`, `Membership`, `Workspace`, `BusinessProfile`.

- [ ] **Step 1: Failing tests** — `test_membership_unique_per_tenant_user` (second insert → IntegrityError); `test_business_cannot_reference_other_tenants_workspace` (insert with workspace of tenant B and tenant_id A → IntegrityError); `test_role_check_constraint` (role `'god'` → IntegrityError).
- [ ] **Step 2:** `uv run pytest tests/integration/test_schema.py -q` → FAIL.
- [ ] **Step 3:** Implement models + migration 0002 (hand-written, reviewed; `downgrade` drops in reverse order).
- [ ] **Step 4:** PASS; `alembic downgrade base && alembic upgrade head` on test DB OK; full suite green.
- [ ] **Step 5:** Commit `P1-01: identity, tenancy and business schema`.

### Task 2: Prototype authentication (FR-IAM-001/003)

**Files:**
- Create: `app/modules/identity/{schemas,repository,service,routes,dependencies,passwords}.py`
- Modify: `app/main.py` (include `/api/v1` router)
- Test: `tests/integration/test_auth.py`

**Interfaces:**
- `POST /api/v1/auth/register {email, password, display_name}` → 201 `ok({"user": UserOut})` + sets cookie. `UserOut = {id, email, display_name}`.
- `POST /api/v1/auth/login {email, password}` → 200 `ok({"user": UserOut})` + cookie; failure 401 `INVALID_CREDENTIALS`.
- `POST /api/v1/auth/logout` → 200 `ok({"signed_out": true})`, revokes session, clears cookie. Idempotent.
- `GET /api/v1/me` → `ok({"user": UserOut, "memberships": [{tenant_id, tenant_name, role}]})`.
- Dependency `get_current_user(request) -> CurrentUser(id: UUID, email: str, display_name: str)`; raises `AppError("UNAUTHENTICATED","Sign in required.",401)`.
- DB session dependency `get_db(request) -> Iterator[sqlalchemy.orm.Session]` (commit on success, rollback on error) in `app/db/session.py`.

- [ ] **Step 1: Failing tests** — register sets HttpOnly cookie and `/me` works; duplicate email case-insensitive → 409 `EMAIL_TAKEN`; short password → 422 field `password`; login wrong password and unknown email → both 401 `INVALID_CREDENTIALS` with identical message; logout then reuse old cookie → 401; expired session (set `expires_at` in past via DB) → 401; `/me` without cookie → 401; password hash in DB starts with `$argon2id$` and token not stored in plaintext.
- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** PASS + ruff/mypy.
- [ ] **Step 5:** Commit `P1-02: prototype-only session authentication`.

### Task 3: Tenants, tenant context and permissions (P1-02, FR-TEN-001/002/005)

**Files:**
- Create: `app/modules/tenants/{schemas,repository,service,routes,dependencies}.py`, `app/core/permissions.py`
- Test: `tests/integration/test_tenants.py`

**Interfaces:**
- `ROLE_PERMISSIONS: dict[str, frozenset[str]]` in `app/core/permissions.py`.
- `TenantContext(tenant_id: UUID, user_id: UUID, role: str)`; dependency `get_tenant_context` reads `X-Tenant-ID`, requires valid UUID + active membership else 404 `NOT_FOUND`; missing header → 400 `TENANT_REQUIRED`.
- `require_permission(perm: str) -> Callable[..., TenantContext]` dependency factory → 403 `FORBIDDEN`.
- `POST /api/v1/tenants {name, region_code?, default_timezone?, locale?, jurisdiction?}` → 201 tenant + creates owner membership + "Main workspace".
- `GET /api/v1/tenants` → caller's tenants with role. `GET /api/v1/tenants/{id}` / `PATCH` (tenant.update) — path id must equal header tenant else 404.
- `TenantOut = {id, name, status, region_code, default_timezone, locale, jurisdiction, role, default_workspace_id}`.

- [ ] **Step 1: Failing tests** — create tenant returns owner role + default workspace; list shows only own tenants; user B GET tenant A (with A's id in header) → 404; garbage header → 404; missing header on a tenant route → 400 `TENANT_REQUIRED`; analyst PATCH → 403; invalid timezone → 422; tenant id immutable (PATCH body `id` ignored).
- [ ] **Step 2–4:** RED → implement → GREEN.
- [ ] **Step 5:** Commit `P1-02: tenant context, membership resolution and permissions`.

### Task 4: Business profiles API (P1-03, P1-04, P1-07, FR-BIZ-001)

**Files:**
- Create: `app/modules/businesses/{schemas,repository,service,routes}.py`
- Test: `tests/integration/test_businesses.py`, `tests/unit/test_business_schemas.py`

**Interfaces:**
- `POST /api/v1/businesses` (business.write) body = profile fields + optional `workspace_id` (defaults to tenant's default workspace; workspace of another tenant → 404) → 201 `BusinessOut` (all fields + `id, tenant_id, workspace_id, version, created_at, updated_at`).
- `GET /api/v1/businesses` (business.read) → `ok([BusinessOut])` scoped by tenant, ordered by `display_name`.
- `GET /api/v1/businesses/{id}`, `PATCH /api/v1/businesses/{id}` (partial; increments `version`; empty body → 422 `VALIDATION_ERROR`).
- Repository functions always take `tenant_id` and filter by it.

- [ ] **Step 1: Failing tests** — unit: schema rejects `Mars/Base`, `in`, `IND`, `javascript:alert(1)`, accepts `Asia/Kolkata`, `IN`, `https://northstar.example`; integration: create/list/get/patch happy path with version 1→2; cross-tenant get/patch/list → 404 / not listed; analyst create → 403; patch with other tenant's business id → 404 and row unchanged.
- [ ] **Step 2–4:** RED → implement → GREEN.
- [ ] **Step 5:** Commit `P1-03/04/07: business profile API with validation and isolation tests`.

### Task 5: Seed and reset-demo (P1-06)

**Files:**
- Create: `services/api/app/seeds/{__init__,demo}.py` (`seed_demo(session) -> SeedResult(created: int, existing: int)`), `services/api/seed_data/businesses/northstar-flow.json`, `brightpath-academy.json`
- Modify: `Makefile` (`seed`: `uv run python -m app.seeds.demo`; `reset-demo`: refuses unless `APP_ENV=local` and DB name in `{aisw_dev}`, then `reset` + `seed`)
- Test: `tests/integration/test_seed.py`

Seed content: Northstar Flow — SaaS workflow automation, IN, Asia/Kolkata, en, `https://northstar-flow.example`, status active. BrightPath Academy — education/online courses, IN, Asia/Kolkata, en, `https://brightpath-academy.example`, status active. Mark fictional in descriptions.

- [ ] **Step 1: Failing test** — `seed_demo` twice → exactly 2 tenants, 2 businesses, 1 user, 2 owner memberships; second run `created == 0`.
- [ ] **Step 2–4:** RED → implement → GREEN. Run `make seed` twice on dev DB.
- [ ] **Step 5:** Commit `P1-06: idempotent demo seed for Northstar Flow and BrightPath Academy`.

### Task 6: Web — auth, tenant switcher, business setup (P1-05)

**Files:**
- Modify: `apps/web/next.config.ts` (rewrites `/api/v1/:path*`, `/health`, `/ready` → `API_INTERNAL_URL` default `http://localhost:8000`), `src/lib/api/client.ts` (generalise to `apiRequest<T>(method, path, body?, opts?)` with `credentials: "include"`, `X-Tenant-ID` from `opts.tenantId`; keep `apiGet` as wrapper; base URL becomes `""` in the browser)
- Create: `src/features/auth/` (LoginForm, RegisterForm), `src/features/tenants/` (TenantProvider context storing active tenant in `localStorage` key `aisw.activeTenant`, TenantSwitcher, CreateTenantForm), `src/features/businesses/` (BusinessList, BusinessForm with field-level errors mapped from `error.details[].field`), routes `src/app/(auth)/login/page.tsx`, `(auth)/register/page.tsx`, `(workspace)/layout.tsx` (redirects to /login on 401; shows "Prototype auth" badge + tenant switcher + sign out), `(workspace)/dashboard/page.tsx`, `(workspace)/business/page.tsx`, `(workspace)/business/new/page.tsx`, `(workspace)/business/[id]/page.tsx`
- Create: `src/lib/validation/business.ts` (`validateBusiness(input) -> Record<field, message>` mirroring server rules for instant feedback; server remains authority)
- Test: `src/lib/api/client.test.ts` (extend), `src/lib/validation/business.test.ts`, `e2e/business-setup.spec.ts` (+ `playwright.config.ts`)

- [ ] **Step 1: Failing unit tests** — `apiRequest` sends `X-Tenant-ID` and JSON body, `credentials: "include"`; `validateBusiness` flags bad timezone/country/website with field keys.
- [ ] **Step 2–4:** RED → implement → GREEN; typecheck, lint, prettier, build.
- [ ] **Step 5: E2E (Playwright, chromium only)** — register new user → create tenant → create business with an invalid timezone (sees field error) → fix → saved → reload page → business still listed → sign out → `/business` redirects to `/login`. Second user cannot see first user's tenant in switcher. Run with API + web started by Playwright `webServer` on 8000/3001.
- [ ] **Step 6:** Commit `P1-05: web sign-in, tenant switcher and business setup pages`.

### Task 7: Sprint exit verification

- [ ] `make reset && make seed`; sign in as seed user in browser; both businesses visible under their own tenant only.
- [ ] Restart Postgres (`brew services restart postgresql@18`) and API → data still present (persistence).
- [ ] `make lint test check-secrets` + Playwright E2E green. Update README sprint table (P1 done) and `.env.example` if keys added. Commit `P1: sprint exit verified`.

**Sprint exit (PDF):** create/edit/list business, restart persistence and isolation tests pass. Acceptance: two businesses in separate tenants/workspaces; cross-tenant access tests deny.
