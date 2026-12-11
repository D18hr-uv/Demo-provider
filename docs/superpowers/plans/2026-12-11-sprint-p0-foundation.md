# Sprint P0 — Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A runnable monorepo: Next.js web app, FastAPI API with validated settings, local Postgres + Alembic baseline, `/health` + `/ready`, structured logs with correlation IDs, and documented setup/dev/test/reset commands.

**Architecture:** Monorepo per PDF codebase blueprint. `services/api` is a FastAPI modular monolith (uv-managed, Python 3.12); `apps/web` is Next.js App Router with strict TypeScript. Postgres and Mailpit run as Homebrew services (ADR-0001); `docker-compose.yml` exists but is UNVERIFIED.

**Tech Stack:** Python 3.12, uv, FastAPI, Pydantic v2 + pydantic-settings, SQLAlchemy 2 + psycopg 3, Alembic, structlog, pytest, Ruff, mypy · Node (installed), npm, Next.js, TypeScript strict, ESLint, Prettier, Vitest · Homebrew postgresql@17, pgvector, mailpit.

**Spec:** `docs/superpowers/specs/2026-12-11-stage-a-prototype-design.md`; source `docs/reference/compendium.txt` ("Sprint P0 — Foundation", "Stage A — Local Investor Prototype Roadmap", API standards §3–4, local endpoints).

## Global Constraints

- Ports: web `3000`, API `8000`, API docs `/docs`, Postgres `5432` (Homebrew default; PDF allows "configured port"), Mailpit UI `8025`, SMTP `1025`.
- Response envelope: `{"data": ..., "meta": {"request_id": "<uuid>"}}`; error envelope: `{"error": {"code", "message", "details": []}, "meta": {"request_id"}}`. No stack traces or secrets in responses.
- Every response carries header `X-Request-ID` (echo the inbound value if it is a valid UUID, else generate uuid4).
- `/health` = liveness (no dependencies). `/ready` = readiness incl. database. Both unversioned; business routes go under `/api/v1`.
- `.env.example` holds names and safe local defaults only; `.env` is git-ignored. Settings validated at startup.
- Databases: `aisw_dev` (dev), `aisw_test` (tests). Role `aisw` / password `aisw_local_only` (local only, documented as such).
- Do not create domain module folders yet (PDF: create a directory when its first task starts).
- Commit messages reference story IDs, e.g. `P0-03: ...`.

## Review Focus

1. Postgres stopped → `/ready` must return 503 with `DEPENDENCY_UNAVAILABLE`, not hang or 500. Test in Task 4 (point at an unused port, connect timeout ≤ 2 s).
2. Missing/invalid `DATABASE_URL` or unknown `APP_ENV` → API refuses to start with a clear message. Test in Task 2.
3. Inbound `X-Request-ID` that is not a UUID (header injection, huge string) → replaced, not echoed. Test in Task 3.
4. Unhandled exception in a route → 500 error envelope with `INTERNAL_ERROR`, no traceback in body, request_id present. Test in Task 3.
5. Re-running `make setup` / `scripts/db-setup.sh` on an already-set-up machine → idempotent, no errors. Verified in Task 6.

---

### Task 1: Repository root and ADR

**Files:**
- Create: `.gitignore`, `.editorconfig`, `.env.example`, `.python-version` (`3.12`), `.nvmrc` (installed Node major), `pyproject.toml` (shared Ruff/mypy/pytest config only), `docs/adr/0001-homebrew-local-services.md`, `CONTRIBUTING.md`

- [ ] **Step 1:** Write files. `.gitignore` covers `.env`, `.venv/`, `node_modules/`, `.next/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `coverage*`, `storage/`, `*.dump`. `.env.example` keys: `APP_ENV=local`, `DATABASE_URL=postgresql+psycopg://aisw:aisw_local_only@localhost:5432/aisw_dev`, `TEST_DATABASE_URL=...aisw_test`, `LOG_LEVEL=INFO`, `CORS_ORIGINS=http://localhost:3000`, `NEXT_PUBLIC_API_URL=http://localhost:8000`. Root `pyproject.toml`: Ruff (line 100, select E,F,I,B,UP), mypy strict on `services/api/app`, pytest `testpaths=["services/api/tests"]`. ADR-0001 records D2/D12 from the spec.
- [ ] **Step 2:** `git add -A && git commit -m "P0-01: repository root, tooling config, ADR-0001"` (exclude the PDF? keep it — it's the spec). Verify `git status` clean.

### Task 2: API skeleton with validated settings (P0-03)

**Files:**
- Create: `services/api/pyproject.toml` (uv project `aisw-api`, deps: fastapi, uvicorn[standard], pydantic-settings, sqlalchemy>=2, psycopg[binary], alembic, structlog; dev: pytest, httpx, ruff, mypy, pytest-cov)
- Create: `services/api/app/__init__.py`, `app/core/config.py`, `app/main.py`
- Test: `services/api/tests/unit/test_config.py`

**Interfaces:**
- Produces: `class Settings(BaseSettings)` with `app_env: Literal["local","test"]`, `database_url: PostgresDsn`-validated str, `log_level: str = "INFO"`, `cors_origins: list[str]`; `get_settings() -> Settings` (lru_cached); `create_app(settings: Settings | None = None) -> FastAPI`; module-level `app = create_app()` is NOT used at import — uvicorn runs `app.main:create_app --factory`.

- [ ] **Step 1: Failing tests** — `test_rejects_unknown_app_env` (`Settings(app_env="prod", database_url=...)` raises `ValidationError`); `test_rejects_non_postgres_url` (`database_url="sqlite:///x"` raises); `test_accepts_local_defaults`.
- [ ] **Step 2:** `cd services/api && uv sync && uv run pytest tests/unit/test_config.py -v` → FAIL (import error).
- [ ] **Step 3:** Implement `Settings` (env_file `../../.env`, extra="ignore"; validator requires scheme starting `postgresql`) and `create_app` (title "AI Sales Workforce API", version "0.1.0", CORS from settings).
- [ ] **Step 4:** Tests PASS; `uv run ruff check . && uv run mypy app` clean.
- [ ] **Step 5:** Commit `P0-03: FastAPI app factory and validated settings`.

### Task 3: Correlation ID, structured logs, envelopes (P0-07)

**Files:**
- Create: `app/core/logging.py`, `app/core/request_context.py`, `app/core/envelope.py`, `app/core/errors.py`
- Modify: `app/main.py` (register middleware + handlers)
- Test: `services/api/tests/unit/test_request_context.py`

**Interfaces:**
- Produces: `request_id_var: ContextVar[str]`; `ok(data: Any) -> dict` returns `{"data": data, "meta": {"request_id": ...}}`; `class AppError(Exception)(code: str, message: str, status_code: int, details: list[dict] | None = None)`; `configure_logging(level: str) -> None` (structlog JSON renderer, merges `request_id` contextvar).

- [ ] **Step 1: Failing tests** (TestClient on `create_app` with a test-only route added in the test):
  - `test_generates_request_id` — response header `X-Request-ID` parses as UUID and equals `body["meta"]["request_id"]` for a route returning `ok({})`.
  - `test_echoes_valid_inbound_request_id`.
  - `test_replaces_invalid_inbound_request_id` — send `"abc\r\nX-Evil: 1"`-free garbage like `"not-a-uuid"` and a 5000-char string → header is a fresh UUID ≠ input.
  - `test_app_error_envelope` — route raises `AppError("POLICY_DENIED","This action is not permitted.",403)` → 403, body `{"error":{"code":"POLICY_DENIED","message":...,"details":[]},"meta":{"request_id":<uuid>}}`.
  - `test_unhandled_exception_is_500_envelope` — route raises `RuntimeError("secret")` → 500, `error.code=="INTERNAL_ERROR"`, `"secret"` not in body text (use `TestClient(app, raise_server_exceptions=False)`).
  - `test_validation_error_envelope` — 422 with `error.code=="VALIDATION_ERROR"`, details list items have `field`.
  - `test_unknown_route_404_envelope` — `error.code=="NOT_FOUND"`.
- [ ] **Step 2:** Run → FAIL.
- [ ] **Step 3:** Implement as pure ASGI/`@app.middleware("http")`; handlers for `AppError`, `RequestValidationError`, `StarletteHTTPException`, `Exception`. Log one `request.completed` line per request with method, path, status, duration_ms.
- [ ] **Step 4:** PASS + ruff + mypy.
- [ ] **Step 5:** Commit `P0-07: correlation ID, structured logging, standard envelopes`.

### Task 4: Local Postgres, Alembic baseline, /health and /ready (P0-04, P0-05, P0-06)

**Files:**
- Create: `scripts/db-setup.sh` (idempotent: start `postgresql@17` service if stopped, create role `aisw` and DBs `aisw_dev`, `aisw_test` if missing), `docker-compose.yml` (postgres pgvector image on 5432 + mailpit, healthchecks, named volume; header comment `# UNVERIFIED on dev machine — see ADR-0001`)
- Create: `services/api/app/db/session.py`, `services/api/alembic.ini`, `services/api/migrations/env.py`, `migrations/versions/0001_baseline.py`, `services/api/app/core/health.py` (router)
- Test: `services/api/tests/integration/test_health.py`, `services/api/tests/conftest.py`

**Interfaces:**
- Produces: `get_engine(settings: Settings) -> Engine` (pool_pre_ping, `connect_args={"connect_timeout": 2}`); `check_database(engine) -> bool`; `Base = DeclarativeBase` subclass in `app/db/base.py` with naming convention for constraints; Alembic `env.py` reads `get_settings().database_url` and `Base.metadata`.
- `GET /health` → 200 `ok({"status":"ok"})`. `GET /ready` → 200 `ok({"status":"ready","checks":{"database":"ok"}})` or 503 `AppError("DEPENDENCY_UNAVAILABLE","A required dependency is unavailable.",503, details=[{"code":"DATABASE_UNAVAILABLE"}])`.
- Baseline migration `0001_baseline`: creates table `system_metadata(key text pk, value text not null, updated_at timestamptz default now())` and inserts `('schema_baseline','P0')` — gives a real row to prove persistence across restart.

- [ ] **Step 1:** `brew install postgresql@17 pgvector mailpit` (check `df -h` first; abort and report if < 3 GB free). Run `scripts/db-setup.sh` twice; second run prints "already exists" and exits 0.
- [ ] **Step 2: Failing tests** — `test_health_ok`; `test_ready_ok_with_database` (uses `TEST_DATABASE_URL`); `test_ready_503_when_database_down` (settings with `localhost:1` → 503, `error.code=="DEPENDENCY_UNAVAILABLE"`, returns in < 5 s); `test_baseline_migration_row` (after `alembic upgrade head` on test DB, `system_metadata` has `schema_baseline='P0'`). `conftest.py` provides `settings` fixture with `app_env="test"` + test URL, and runs `alembic upgrade head` against `aisw_test` once per session.
- [ ] **Step 3:** Run → FAIL.
- [ ] **Step 4:** Implement session, health router, Alembic config + baseline.
- [ ] **Step 5:** PASS; `uv run alembic upgrade head` on `aisw_dev` succeeds; `alembic downgrade base && alembic upgrade head` round-trips.
- [ ] **Step 6:** Persistence check: `brew services restart postgresql@17`, then `psql ... -c "select value from system_metadata where key='schema_baseline'"` → `P0`.
- [ ] **Step 7:** Commit `P0-04/05/06: local Postgres, Alembic baseline, health and readiness`.

### Task 5: Web app (P0-02)

**Files:**
- Create: `apps/web/` via `npx create-next-app@latest apps/web --ts --eslint --app --src-dir --no-tailwind --import-alias "@/*" --use-npm` (Tailwind off to save deps; plain CSS modules).
- Create: `apps/web/src/lib/api/client.ts`, `apps/web/src/app/page.tsx` (replace), `apps/web/src/components/status/ApiStatus.tsx`, `apps/web/vitest.config.ts`
- Test: `apps/web/src/lib/api/client.test.ts`

**Interfaces:**
- Produces: `apiGet<T>(path: string, init?: RequestInit): Promise<ApiResult<T>>` where `type ApiResult<T> = { ok: true; data: T; requestId: string } | { ok: false; error: { code: string; message: string }; requestId: string | null }`; base URL from `NEXT_PUBLIC_API_URL`. Network failure maps to `{ ok:false, error:{code:"NETWORK_ERROR", ...}, requestId:null }`.
- Home page: product name "AI Sales Workforce", a "Stage A — local prototype" badge, and a client component showing API `/ready` status (Ready / Not ready + code).

- [ ] **Step 1: Failing tests** (Vitest, mock `fetch`): parses success envelope; parses error envelope (503 → `ok:false`, code `DEPENDENCY_UNAVAILABLE`); network rejection → `NETWORK_ERROR`.
- [ ] **Step 2:** `npm test` → FAIL. **Step 3:** implement. **Step 4:** `npm test`, `npx tsc --noEmit`, `npm run lint`, `npm run build` all pass. Ensure `tsconfig` has `"strict": true`.
- [ ] **Step 5:** Commit `P0-02: Next.js web app with API status`.

### Task 6: Makefile, README, end-to-end P0 exit check (P0-08)

**Files:**
- Create: `Makefile`, `README.md`, `scripts/check-secrets.sh`
- Modify: `.env.example` if anything was added.

Makefile targets: `setup` (brew services start, db-setup.sh, `cp -n .env.example .env`, `uv sync`, `npm ci`, `alembic upgrade head`), `dev-api` (uvicorn factory on 8000 --reload), `dev-web`, `test` (pytest + vitest), `lint` (ruff, mypy, eslint, tsc), `reset` (drop/recreate `aisw_dev`, migrate), `teardown` (stop brew services), `check-secrets`. `check-secrets.sh` fails if tracked files contain `.env` (other than `.env.example`) or patterns like `sk-ant-`, `AKIA[0-9A-Z]{16}`, `-----BEGIN .*PRIVATE KEY-----`.

- [ ] **Step 1:** Write files. README: purpose, Stage A status, capability-mode legend, prerequisites, quick start, URLs, commands, Docker = UNVERIFIED note.
- [ ] **Step 2: Fresh-clone verification:** `git clone . /private/tmp/.../p0-clone && cd ... && make setup && make test && make lint && make check-secrets` → all pass. Run API + web from the clone; `curl localhost:8000/health` → 200, `/ready` → 200, `localhost:3000` HTML contains "AI Sales Workforce"; Playwright/browser check that status shows Ready. Run `make setup` a second time → exit 0 (idempotent).
- [ ] **Step 3:** Commit `P0-08: Makefile, README, secret check; P0 exit verified`.

**Sprint exit (PDF):** fresh clone starts with documented commands; health/readiness pass; volume (here: Homebrew data dir) preserves data; no secret committed.
