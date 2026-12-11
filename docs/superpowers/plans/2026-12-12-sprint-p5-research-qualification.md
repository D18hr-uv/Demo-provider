# Sprint P5 — Research and Qualification Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A lead is researched through permitted adapters (its own CRM record plus prepared synthetic evidence — no live web), producing dated, sourced facts a person can verify or reject; it is then scored against the business's versioned ICP by a deterministic engine whose result is explainable (per-criterion sub-scores, evidence, missing data, reason codes), repeatable, free of sensitive attributes, overridable by a human with an audited reason, and measured by an evaluation set.

**Architecture:** New module `research` (research_runs, research_items; adapter protocol with `crm_record` and `synthetic_web` adapters) and module `qualification` (icp_profiles versions; pure `engine.score(facts, rules, as_of) -> ScoreResult`; lead_scores append-only; score_overrides append-only; evaluation runner). Research runs synchronously inside the request and records a run row with per-adapter status (the durable task/outbox is P6). Web adds a research + qualification panel on lead detail, a score column on the lead list, and an ICP editor per business.

**Tech Stack:** no new dependencies. `Decimal` (ROUND_HALF_UP) for all score arithmetic.

**Spec:** `docs/superpowers/specs/2026-12-11-stage-a-prototype-design.md` (D10: deterministic provider, no external calls); source `docs/reference/compendium.txt`: Sprint P5 (P5-01…07, ~5235), P5 roadmap and acceptance (~5028), EP-08 (~5924), Qualification model (~3943), lineage metadata (~2861), data model `icp_profiles` / `lead_scores` / `research_items` (~2655, ~2699), API `POST /leads/{id}/research`, `POST /leads/{id}/qualify` (~3074), UX-011/012/013 (~3391) and lead detail wireframe (~3600), UX principles (~3449), FR-BIZ-003, FR-LEAD-004/008/009 (~1334, ~1358).

## Global Constraints

- Requirement IDs in tests/docstrings: FR-LEAD-004, FR-LEAD-008, FR-LEAD-009, FR-BIZ-003.
- **Fact vocabulary (closed allowlist)** — every research item and every ICP rule uses only: `industry` (text), `employee_count` (int), `country` (ISO-2), `company_domain` (text), `job_title` (text), `stated_need` (text), `timing_signal` (text, with `observed_at` date), `budget_signal` (one of `confirmed`, `likely`, `none`). Never: name, email, phone, age, gender, religion, caste, ethnicity, nationality, health, disability, sexual orientation, marital status, political or union membership. An ICP referencing a listed sensitive attribute → 422 `SENSITIVE_ATTRIBUTE`; any other unknown field → 422 `RULE_FIELD_NOT_ALLOWED`.
- **Research items** carry lineage: `fact_key`, `value_json`, `excerpt`, `source_class` (`crm_record` | `synthetic_web`), `provider`, `adapter_version`, `source_uri`, `observed_at` (date the evidence describes, nullable), `retrieved_at`, `expires_at` (retrieved + 180 days), `confidence` (0.00–1.00), `extraction_method`, `rights_basis` (`customer_upload` | `synthetic_demo`), `status` (`unverified` | `verified` | `rejected` | `withdrawn`), `reviewed_by`, `reviewed_at`, `run_id`. Unique per `(tenant, lead, fact_key, source_uri)`: a refresh updates in place — same value keeps the review status, a changed value resets it to `unverified`; items an adapter no longer returns after a *successful* run become `withdrawn`.
- **Adapters:** `crm_record` (job_title from contact title, country from company then contact, company_domain, industry/size from company, stated_need from notes; confidence 0.90, notes 0.60; `source_uri = lead-source:<source_id>#<source_ref>`). `synthetic_web` reads `seed_data/research/<domain>.json` (fixture per company domain; label SIMULATED in UI; unknown domain → zero facts, never fabricated). An adapter exception marks that adapter `failed` in the run (`run.status = partial` or `failed` if all failed), creates no facts from it and withdraws nothing.
- **Run:** `POST /leads/{id}/research` → 201 run `{id, status: completed|partial|failed, adapters: [{name, version, status, facts, error_code}], started_at, finished_at}`; activity `lead.researched`; a lead in stage `new` moves to `researched`.
- **ICP versions** (`icp_profiles`): per business; each save is a new immutable row `version = max+1`, becomes `active`, previous active → `archived`. Body: `weights` (`company_fit`, `need`, `role`, `timing`, `commercial`, `data_confidence`; non-negative ints summing to 100; default 30/25/15/15/10/5), `company_fit` `{industries[], countries[], employee_min, employee_max}`, `role` `{title_keywords[]}`, `need` `{keywords[]}`, `timing` `{window_days}` (1–730, default 180), `commercial` `{}` (uses budget_signal), `exclusions[]` `{field, op: in|lt|gt, value, reason}`, `qualify_threshold` (1–100, default 60). Keywords matched case-insensitively as whole words/phrases.
- **Engine** (pure, no DB, no clock): per criterion `status` `matched` | `partial` | `unmatched` | `missing` | `not_configured`, `sub_score` ∈ [0,1], `points = weight × sub_score`. Missing evidence contributes 0 points **and is never unmatched**. `company_fit` = mean of configured checks that have evidence; `role`/`need` = 1 if any keyword hits any fact, else 0; `timing` = 1 if a signal is within `window_days` of `as_of`, else 0 (stale); `commercial` = confirmed 1 / likely 0.5 / none 0; `data_confidence` = coverage (weight share of criteria with evidence) × mean confidence of used facts. Facts used: status not `rejected`/`withdrawn`, `expires_at` ≥ as_of; for each key prefer `verified`, then higher confidence, then latest retrieved, then id. `score` = Σ points rounded half-up to int (scale 100); `confidence` = data_confidence sub-score (2 dp). `missing_potential` = Σ weights of missing criteria. **Result:** any exclusion fires on evidence → `excluded`; else score ≥ threshold → `qualified`; else score + missing_potential ≥ threshold → `needs_research`; else `not_qualified`. Exclusion fields with no evidence never exclude (listed under missing). Reason codes e.g. `ROLE_MATCHED`, `NEED_MISSING`, `TIMING_STALE`, `EXCLUDED_COUNTRY`, `BELOW_THRESHOLD`.
- **Scores** (`lead_scores`, append-only, trigger rejects UPDATE/DELETE): `score`, `scale`, `confidence`, `result`, `criteria_json` (each with evidence `{item_id, source_uri, retrieved_at, observed_at, excerpt}`), `missing`, `reason_codes`, `exclusions_json`, `icp_profile_id`, `rule_version`, `engine_version` (`score-engine/1`), `as_of`, `input_hash` (sha256 of canonical facts + rule id/version + engine version + as_of). `POST /leads/{id}/qualify` → 201 new score; if the latest score has the same `input_hash` → 200 returning it (no duplicate). Activity `lead.qualified` (summary includes result + score); stage `new`/`researched` → `qualified` when result is `qualified`. ICP lookup: lead's business active ICP, else the tenant's only active ICP, else 422 `ICP_NOT_CONFIGURED`.
- **Override** (`score_overrides`, append-only): `POST /leads/{id}/scores/{score_id}/override` `{result: qualified|not_qualified|excluded, reason}` (reason trimmed ≥ 10 chars else 422 `REASON_REQUIRED`); only against the lead's latest score (else 409 `SCORE_SUPERSEDED`); activity `lead.score_overridden` with from/to/reason; effective result = latest override on that score. A new score starts without override; the old override stays in history.
- **Permissions:** `icp.read` all roles; `icp.manage` owner, admin, sales_manager; `lead.research` and `lead.qualify` = lead.write roles; `lead.score_override` owner, admin, sales_manager.
- Read routes: `GET /leads/{id}/research` (items + runs), `PATCH /leads/{id}/research/items/{item_id}` `{status: verified|rejected}`, `GET /leads/{id}/scores` (history with overrides), lead list/detail include `latest_score {score, confidence, result, effective_result, rule_version}`; list filter `result=`.

## Review Focus

1. Lead with almost no evidence (title only) against a strict ICP → `needs_research`, never `not_qualified`; UI says “not counted against”. Task 3.
2. Same lead, same facts, same ICP version, same as_of scored twice (and facts inserted in a different order) → identical score, criteria and `input_hash`; changing contact name/email/phone changes nothing. Tasks 3, 5.
3. Rejected or withdrawn fact must not be used; a rejected fact that a refresh returns again stays rejected. Tasks 1, 3.
4. Adapter failure mid-run → no fabricated facts, earlier facts not withdrawn, run shows the failure. Task 1.
5. Exclusion on a field with no evidence (country unknown, exclusion country=XX) → not excluded, flagged missing; tenant B cannot read/score/override tenant A's lead or ICP. Tasks 2, 3.

---

### Task 1: Research evidence schema, adapters, research run (P5-01, P5-02)
**Files:** `app/modules/research/{models,adapters,schemas,service,routes}.py`, migration `0010_p5_research.py`, `seed_data/research/*.json`, permissions, conftest truncation.
**Interfaces:** `Adapter` protocol `name, version, fetch(lead) -> list[FactDraft]`; `service.run_research(db, ctx, lead_id) -> ResearchRun`; `service.usable_facts(db, tenant_id, lead_id) -> list[ResearchItem]`; `ADAPTERS` list (tests monkeypatch it).
- [ ] RED: run on a seeded-domain lead → crm_record + synthetic_web facts with lineage; unknown domain → only crm_record facts; Review Focus 3 and 4; refresh same value keeps `verified`, changed value resets; lead moves new → researched with `lead.researched`; analyst 403; cross-tenant 404.
- [ ] GREEN; commit.

### Task 2: ICP schema, validation, versioning (P5-03)
**Files:** `app/modules/qualification/{models,rules,schemas,service,routes}.py`, migration `0011_p5_qualification.py` (icp_profiles, lead_scores, score_overrides + append-only triggers).
**Interfaces:** `rules.IcpRules` (pydantic) with `validate_rules(body) -> IcpRules`; routes `GET/POST /businesses/{id}/icp`, `GET /businesses/{id}/icp/versions`.
- [ ] RED: defaults; weights ≠ 100 → 422 `WEIGHTS_INVALID`; `{"field":"gender"}` → 422 `SENSITIVE_ATTRIBUTE`; `{"field":"email"}` → `RULE_FIELD_NOT_ALLOWED`; save twice → versions 1 (archived), 2 (active); sales_member 403; other tenant's business 404.
- [ ] GREEN; commit.

### Task 3: Score engine, qualify, explanation (P5-04, P5-05 API)
**Files:** `app/modules/qualification/engine.py`, service/routes additions; crm list/detail `latest_score`.
**Interfaces:** `engine.score(facts: list[Fact], rules: IcpRules, rule_version: int, as_of: date) -> ScoreResult`; `Fact(item_id, key, value, confidence, status, retrieved_at, observed_at, expires_at, source_uri, excerpt)`.
- [ ] RED (engine unit table): full match → qualified with exact points; Review Focus 1, 2, 5; stale timing → `TIMING_STALE`; verified beats higher-confidence unverified; expired fact ignored; weights 0 → `not_configured`; rounding half-up. API: qualify 201 then 200 same hash; activity + stage move; `ICP_NOT_CONFIGURED`; list `result=` filter.
- [ ] GREEN; commit.

### Task 4: Human override audit (P5-06)
- [ ] RED: override with reason → effective result + activity with from/to/reason; short reason 422; sales_member 403; override on superseded score 409; UPDATE/DELETE on lead_scores and score_overrides raises.
- [ ] GREEN; commit.

### Task 5: Evaluation set and quality report (P5-07)
**Files:** `seed_data/evaluation/qualification-cases.json` (≥ 24 labelled cases: positive, negative, missing-evidence, excluded, stale, sensitive-perturbation pairs), `app/modules/qualification/evaluation.py` (`run_evaluation(cases) -> EvalReport`), `python -m app.modules.qualification.evaluation` → `docs/reports/qualification-eval.md`, `make eval`.
- [ ] RED: report computes accuracy, precision/recall for `qualified`, confusion matrix, `missing_as_negative = 0`, `repeatable = true`, `sensitive_invariant = true`; committed cases all pass.
- [ ] GREEN; commit with generated report.

### Task 6: Seed — ICPs, research fixtures, scored demo leads
- [ ] RED: seed creates an active ICP per business (JSON key `icp`), researches + qualifies the first 12 leads per tenant with a mix of qualified / needs_research / not_qualified / excluded; re-seed adds nothing.
- [ ] GREEN; commit.

### Task 7: Web — research workspace, qualification panel, override, ICP editor, list score (P5-05 UI)
**Files:** `src/features/qualification/*`, `src/features/research/*`, lead detail sections, `src/app/(workspace)/businesses/[id]/icp/page.tsx`, lead list score/result column + filter, E2E `e2e/qualification.spec.ts`.
- Lead detail: “Research” (Run research button, facts table: fact, value, source + SIMULATED/CRM badge, observed/retrieved dates, confidence, status, Verify/Reject) and “Qualification” (Score N/100 · Confidence · Rule version · result badge; criteria rows with points/weight, status words, evidence links with dates; missing data “not counted against this lead”; exclusions; override form with reason; history). Never show a score without its reasons.
- [ ] vitest for result/criterion wording helpers; E2E: set ICP → open lead → research → qualify → see criteria and evidence → override with reason → timeline shows it.
- [ ] typecheck, lint, build; commit.

### Task 8: Sprint exit
- [ ] `make migrate seed`; browser check both tenants; `make lint test e2e eval check-secrets`; README P5 done; commit.
