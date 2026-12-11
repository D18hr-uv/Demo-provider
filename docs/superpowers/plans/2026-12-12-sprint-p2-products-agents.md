# Sprint P2 — Products, Agents and Governance Skeleton Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Businesses get products/services with dated price facts and approved/prohibited claims; tenants get role-specific agents with versioned configuration and least-privilege tool grants; a deterministic policy service records ALLOW/DENY/REQUIRE_APPROVAL decisions for proposed agent tool calls.

**Architecture:** New modules `catalog` (products, price facts, claims), `agents` (agents, agent_versions, tool grants), `tools` (code-defined tool manifest), `governance` (policy evaluation + `policy_decisions` records). Same request pipeline and tenant scoping as P1. Web adds products/claims to the business page, an agent directory/editor, and a "test an action" panel.

**Tech Stack:** unchanged from P1.

**Spec:** `docs/superpowers/specs/2026-12-11-stage-a-prototype-design.md`; source `docs/reference/compendium.txt`: Sprint P2 (P2-01…P2-07), FR-BIZ-002, FR-AGENT-001/002/004, FR-GOV-001/002/003/005, agent definition contract, tool execution contract, policy evaluation algorithm, EP-03/EP-04/EP-05 acceptance, data model (products_services, approved_claims, agents, agent_tool_grants).

## Global Constraints

- All new tables tenant-owned (`tenant_id` FK, indexed); child rows also carry `tenant_id` and use composite FKs `(parent_id, tenant_id)` → parent `(id, tenant_id)` so cross-tenant references are impossible (P1 pattern).
- Cross-tenant/unknown IDs → 404 `NOT_FOUND` via `not_found()` (fresh instance). Permission failures 403.
- New permissions: `catalog.read` (all roles), `catalog.write` (owner, admin), `agent.read` (all), `agent.manage` (owner, admin), `governance.evaluate` (owner, admin, sales_manager), `governance.read` (all).
- **Price facts:** `amount` NUMERIC(14,2) ≥ 0, `currency` ISO-4217 3 uppercase letters, `unit` (e.g. "per user / month"), `valid_from` date (required), `valid_to` date nullable, `valid_to ≥ valid_from`. A price is *current* on date D iff `valid_from ≤ D` and (`valid_to` is null or `D ≤ valid_to`). "Missing" = no current price → API reports `pricing_status: "MISSING"`; never fall back to an expired price.
- **Claims:** `kind` ∈ {`approved`, `prohibited`}; `status` ∈ {`draft`, `active`, `retired`}; `evidence` text required for `approved`; `valid_from` required, `valid_to` nullable. *Usable* on D iff kind=approved ∧ status=active ∧ within window. Prohibited claims are always listed for agents as "must not say".
- **Agent roles (PDF §2 Agent types):** `research`, `qualification`, `sales_strategy`, `outreach`, `conversation`, `scheduling`, `demo_host`, `follow_up`, `crm_assistant`, `generalist`.
- **Autonomy presets (FR-GOV-003):** `assistant` (default), `supervised`, `autonomous`, `advanced`.
- **Agent status:** `draft` | `active` | `paused`. Every create/update writes an immutable `agent_versions` row (version 1, 2, …) with a full config snapshot + `prompt_version` (string, default `"v1"`); agent's `current_version` = latest. Material actions will reference `(agent_id, version)` (FR-AGENT-004).
- **Tool manifest (code):** `ToolSpec(name, version, description, risk_class, side_effect, scopes, provider_modes)`. `risk_class` ∈ {`read_only`, `internal_write`, `external_side_effect`}. Initial tools: `knowledge.search` (read_only), `lead.read` (read_only), `crm.note.create` (internal_write), `email.send` (external_side_effect, provider modes LOCAL_REAL/SIMULATED), `meeting.book` (external_side_effect).
- Grants only for tools in the manifest; scopes ⊆ tool scopes. Grants are changed only through the human API by `agent.manage` holders — there is no agent-actor path to grants or presets ("an agent cannot grant itself tools").
- **Policy (deterministic, version `gov-2026.12-p2`):** evaluation order — agent not found/other tenant → 404; agent status ≠ active → DENY `AGENT_NOT_ACTIVE`; tool unknown → DENY `UNKNOWN_TOOL`; tool not granted → DENY `TOOL_NOT_GRANTED`; requested scope not granted → DENY `SCOPE_NOT_GRANTED`; then by risk class × preset: read_only → ALLOW `POLICY_PASS`; internal_write → `assistant`: REQUIRE_APPROVAL `APPROVAL_REQUIRED`, else ALLOW; external_side_effect → `autonomous`/`advanced`: ALLOW, else REQUIRE_APPROVAL. Every evaluation persists a `policy_decisions` row: `tenant_id, agent_id, agent_version, tool_name, risk_class, outcome, reason_codes text[], policy_version, inputs_hash (sha256 of canonical JSON of the evaluated inputs), actor_user_id, created_at`. Fail closed: any missing input → DENY `MISSING_POLICY_INPUT`.
- Seed: Northstar Flow — product "Northstar Flow Platform" (₹ INR 1,499.00 per user/month from 2026-01-01, plus an expired 2025 price), approved claim "Reduces manual approval steps" with evidence, prohibited claim "Guaranteed ROI"; agents "Nia — Research" (research, read-only grants) and "Owen — Outreach" (outreach, `email.send` + `knowledge.search`). BrightPath Academy — service "Data Analytics Professional Course" (INR 45,000.00 per learner), claims, agents "Riya — Qualification" and "Dev — Follow-up". Seed stays idempotent.

## Review Focus

1. Price valid_to before valid_from, negative amount, lowercase currency → 422 with field names. Task 1.
2. Today exactly equal to `valid_to` counts as current; day after does not (boundary). Task 1.
3. Granting a tool not in the manifest, or a scope the tool doesn't have → 422. Task 3.
4. Paused agent with a granted read-only tool → DENY `AGENT_NOT_ACTIVE`, and the decision is still recorded. Task 4.
5. Tenant B evaluating an action for tenant A's agent → 404, no decision row written for tenant A. Task 4.

---

### Task 1: Catalog — products, price facts, claims (P2-01, P2-02)

**Files:** `app/modules/catalog/{models,schemas,repository,service,routes}.py`, migration `0003_catalog.py`, `app/core/permissions.py` (add catalog perms), `tests/integration/test_catalog.py`, `tests/unit/test_catalog_rules.py`; conftest `APP_TABLES` updated.

**Interfaces:**
- Tables `products_services(tenant_id, business_id → business_profiles(id, tenant_id), name, kind ('product'|'service'), description, status ('active'|'retired'))`, `price_facts(tenant_id, product_id → products_services(id,tenant_id), label, amount, currency, unit, valid_from, valid_to)`, `claims(tenant_id, business_id, product_id nullable, text, kind, status, evidence, valid_from, valid_to)`. Requires `unique(id, tenant_id)` on business_profiles and products_services.
- Pure functions (unit-tested): `is_current(valid_from: date, valid_to: date | None, on: date) -> bool`; `current_price(prices: list[PriceFact], on: date) -> PriceFact | None` (latest `valid_from` among current).
- Routes: `POST/GET /api/v1/businesses/{business_id}/products`; `GET/PATCH /api/v1/products/{id}`; `POST/GET /api/v1/products/{id}/prices`; `POST/GET /api/v1/businesses/{business_id}/claims`; `PATCH /api/v1/claims/{id}`; `GET /api/v1/businesses/{business_id}/facts?on=YYYY-MM-DD` → `{products: [{id, name, kind, current_price | null, pricing_status: "CURRENT"|"MISSING"}], usable_claims: [...], prohibited_claims: [...], as_of}`.
- [ ] RED: unit tests for `is_current` boundaries and `current_price` (expired only → None; two current → latest valid_from); integration: create product + prices, `/facts` shows current price; only-expired product → `pricing_status: "MISSING"`; claim draft/retired/expired/prohibited excluded from `usable_claims`; validation 422s (Review Focus 1); cross-tenant product/claim → 404; analyst write → 403.
- [ ] GREEN, ruff/mypy, commit `P2-01/02: products, dated price facts and claims`.

### Task 2: Agents and versions (P2-03, FR-AGENT-001/002/004)

**Files:** `app/modules/agents/{models,schemas,repository,service,routes}.py`, migration `0004_agents.py`, `tests/integration/test_agents.py`.

**Interfaces:**
- Tables `agents(tenant_id, business_id nullable → business_profiles(id,tenant_id), name, role, objective, language, tone, disclosure, autonomy_preset, knowledge_scope jsonb default '[]', status, current_version)`, `agent_versions(tenant_id, agent_id → agents(id,tenant_id), version, config jsonb, prompt_version, created_by_user_id, created_at, unique(agent_id, version))`.
- `POST /api/v1/agents` (agent.manage) → 201 `AgentOut` (version 1). `GET /api/v1/agents`, `GET /api/v1/agents/{id}` (includes `grants`), `PATCH /api/v1/agents/{id}` (new version on every change; empty → 422), `GET /api/v1/agents/{id}/versions`.
- Default disclosure: `"I'm {name}, an AI assistant for {business display name or tenant name}."`.
- [ ] RED: create/list/get; patch makes version 2 and versions list has 2 immutable snapshots (v1 config unchanged); invalid role/preset → 422; analyst create → 403; cross-tenant → 404; business_id of another tenant → 404.
- [ ] GREEN, commit `P2-03: agent profiles with immutable versions`.

### Task 3: Tool manifest and grants (P2-04)

**Files:** `app/modules/tools/{__init__,manifest}.py`, `app/modules/agents/grants.py` (or within service), migration `0005_agent_tool_grants.py`, `tests/unit/test_manifest.py`, `tests/integration/test_grants.py`.

**Interfaces:**
- `TOOLS: dict[str, ToolSpec]`; `get_tool(name) -> ToolSpec | None`.
- Table `agent_tool_grants(tenant_id, agent_id → agents(id,tenant_id), tool_name, scopes text[], limits_json jsonb, granted_by_user_id, unique(agent_id, tool_name))`.
- `GET /api/v1/tools` → manifest (name, description, risk_class, scopes). `PUT /api/v1/agents/{id}/grants` body `{grants: [{tool_name, scopes?: [] (default all tool scopes), limits?: {}}]}` replaces the full grant set (agent.manage); creates a new agent version recording the grant set. `GET /api/v1/agents/{id}/tools` → only granted tools with their specs.
- [ ] RED: unknown tool → 422 field `grants`; scope not in tool → 422; replace semantics; agent tools list shows only granted; analyst PUT → 403; version bumps on grant change.
- [ ] GREEN, commit `P2-04: tool manifest and least-privilege grants`.

### Task 4: Governance decision service (P2 "policy decision record and basic action classes")

**Files:** `app/modules/governance/{models,schemas,policy,service,routes}.py`, migration `0006_policy_decisions.py`, `tests/unit/test_policy.py`, `tests/integration/test_governance.py`.

**Interfaces:**
- `evaluate(inputs: PolicyInputs) -> Decision` pure function in `policy.py`; `PolicyInputs(agent_status, autonomy_preset, tool: ToolSpec | None, grant_scopes: list[str] | None, requested_scopes: list[str])`; `Decision(outcome: Literal["ALLOW","DENY","REQUIRE_APPROVAL"], reason_codes: list[str], policy_version: str)`.
- `POST /api/v1/governance/evaluate {agent_id, tool_name, scopes?: []}` (governance.evaluate) → `{decision_id, outcome, reason_codes, policy_version, inputs_hash, agent_version}`; persists row. `GET /api/v1/governance/decisions?agent_id=` (governance.read), newest first, max 100.
- [ ] RED: unit table of preset × risk class outcomes; DENY order (paused before unknown tool, etc.); integration: decision persisted with hash; Review Focus 4 & 5; inputs_hash stable for same inputs.
- [ ] GREEN, commit `P2: deterministic policy decisions with recorded reasons`.

### Task 5: Seed extension

**Files:** `seed_data/businesses/*.json` (add `products`, `claims`, `agents`), `app/seeds/demo.py`, `tests/integration/test_seed.py`.
- [ ] RED: after seed: 2 products, 3 price facts, ≥4 claims, 4 agents with expected roles and grants; `/facts` for Northstar shows INR 1499.00 current (not the expired 2025 price); idempotent second run. GREEN; commit `P2: seed products, claims and agents for both businesses`.

### Task 6: Web — catalog, agent directory/editor, policy test (P2-05, P2-06)

**Files:** `src/features/catalog/` (ProductsPanel with price facts + add price form, ClaimsPanel), shown on `/business/[id]`; `src/app/(workspace)/agents/page.tsx`, `agents/new/page.tsx`, `agents/[id]/page.tsx` (Suspense wrapper as P1) with `src/features/agents/` (AgentForm, ToolGrants checklist with risk labels, VersionHistory, PolicyTester showing outcome + reason codes); nav link "Agents"; `src/lib/validation/price.ts` (+ test).
- [ ] RED: vitest for `validatePrice` (amount, currency, date order). GREEN.
- [ ] E2E `e2e/agents.spec.ts`: owner creates business, adds product + price (sees "current"), adds an approved claim; creates agent (outreach), grants `knowledge.search` only; policy test `email.send` → DENY `TOOL_NOT_GRANTED`; grants `email.send` → REQUIRE_APPROVAL (assistant preset); version history shows ≥3 versions. Run with existing P1 E2E.
- [ ] typecheck/lint/prettier/build; commit `P2-05/06: catalog, agent editor and policy tester UI`.

### Task 7: Sprint exit

- [ ] `make reset-demo`; browser: Northstar and BrightPath each show their own products/claims/agents (same UI, different configs — "without code changes"); policy tester on seeded agents gives expected outcomes.
- [ ] `make lint test e2e check-secrets`; README sprint table P2 done; commit.

**Sprint exit (PDF):** two business configurations and two role-specific agents exist without code changes; agent can only see granted tools/knowledge; tests for missing/expired pricing and disabled agent.
