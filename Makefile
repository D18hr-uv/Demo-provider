# AI Sales Workforce — local developer commands (macOS, Stage A). See README.md.
BREW      ?= /opt/homebrew/bin/brew
PG        := postgresql@18
PG_BIN     = $(shell $(BREW) --prefix $(PG))/bin
API_DIR   := services/api
WEB_DIR   := apps/web
API_PORT  ?= 8000
WEB_PORT  ?= 3000

.PHONY: evidence investor-run capability-matrix help setup services dev-api dev-web dev-sample migrate worker eval test test-api test-web lint format \
        reset reset-demo seed teardown check-secrets e2e dev-livekit dev-host

help:
	@grep -E '^[a-z-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  %-14s %s\n", $$1, $$2}'

setup: ## Install deps, start local services, create DBs, migrate (idempotent)
	@command -v uv >/dev/null || (echo 'uv is required: https://docs.astral.sh/uv/' && exit 1)
	@command -v node >/dev/null || (echo 'Node.js is required (see .nvmrc)' && exit 1)
	$(BREW) list $(PG) pgvector >/dev/null 2>&1 || $(BREW) install $(PG) pgvector
	@command -v mailpit >/dev/null || $(BREW) list mailpit >/dev/null 2>&1 || $(BREW) install mailpit
	@command -v livekit-server >/dev/null || $(BREW) install livekit
	$(MAKE) services
	scripts/db-setup.sh
	@test -f .env || (cp .env.example .env && echo "created .env from .env.example")
	cd $(API_DIR) && uv sync
	cd $(API_DIR) && uv run playwright install chromium
	cd $(WEB_DIR) && npm ci
	$(MAKE) migrate

services: ## Start Postgres and Mailpit (Homebrew services; a Mailpit already listening on :1025 is reused)
	$(BREW) services start $(PG)
	@nc -z localhost 1025 2>/dev/null && echo "mailpit: already running on :1025" || $(BREW) services start mailpit

dev-api: ## Run the API on :8000 with reload
	cd $(API_DIR) && uv run uvicorn app.main:create_app --factory --reload --port $(API_PORT)

dev-web: ## Run the web app on :3000
	cd $(WEB_DIR) && npm run dev -- --port $(WEB_PORT)

dev-sample: ## Sample product the AI host demonstrates (http://127.0.0.1:8300, synthetic data)
	cd services/api && uv run python -m app.sample_product

dev-livekit: ## Run the local LiveKit meeting server on :7880 (LIVEKIT_BIND=0.0.0.0 for the same Wi-Fi)
	livekit-server --dev --bind $${LIVEKIT_BIND:-127.0.0.1}

dev-host: ## Run the AI demo host worker (joins due demo rooms)
	cd $(API_DIR) && uv run python -m app.modules.meeting.host_worker

migrate: ## Apply database migrations to the dev database
	cd $(API_DIR) && uv run alembic upgrade head

test: test-api test-web ## Run all tests

test-api:
	cd $(API_DIR) && uv run pytest -q

test-web:
	cd $(WEB_DIR) && npm test

e2e: ## Browser end-to-end tests (own API :8100 + web :3100 on the test DB)
	cd $(WEB_DIR) && npm run e2e

lint: ## Lint, format-check and type-check everything
	cd $(API_DIR) && uv run ruff check . && uv run ruff format --check . && uv run mypy app
	cd $(WEB_DIR) && npm run lint && npm run format && npm run typecheck

format: ## Auto-format code
	cd $(API_DIR) && uv run ruff check --fix . && uv run ruff format .
	cd $(WEB_DIR) && npx prettier --write src

reset: ## Drop and recreate the dev database and local file storage, then migrate (DESTROYS local dev data)
	cd $(API_DIR) && uv run python -m app.seeds.guard
	rm -rf storage/objects
	$(PG_BIN)/psql -h localhost -p $${PGPORT:-5432} -d postgres -v ON_ERROR_STOP=1 -c "DROP DATABASE IF EXISTS aisw_dev WITH (FORCE)"
	scripts/db-setup.sh
	$(MAKE) migrate

worker: ## Run the background worker: agent runs + knowledge jobs; recovers work after a crash (Ctrl+C stops)
	cd $(API_DIR) && uv run python -m app.modules.orchestration.worker

eval: ## Run the qualification evaluation set and rewrite docs/reports/qualification-eval.md
	cd $(API_DIR) && uv run python -m app.modules.qualification.evaluation

evidence: ## Collect the investor evidence pack for this commit (docs/investor/evidence/<sha>/)
	bash scripts/evidence-pack.sh

investor-run: ## Run the investor script end to end 3x from clean resets of the TEST database
	bash scripts/investor-run.sh 3

capability-matrix: ## Regenerate docs/investor/capability-matrix.md from the capability registry
	cd services/api && PYTHONPATH=. uv run python ../../scripts/gen_capability_matrix.py

seed: ## Load synthetic demo data (idempotent; login founder@example.test / local-demo-password)
	cd $(API_DIR) && uv run python -m app.seeds.demo

reset-demo: reset seed ## Reset the dev database and reseed demo data

teardown: ## Stop local services (data is kept)
	-$(BREW) services stop $(PG)
	-$(BREW) services stop mailpit

check-secrets: ## Fail if secrets or .env files are tracked
	scripts/check-secrets.sh
