# Sprint P4 — Leads and CRM Base Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tenant imports leads from a CSV through upload → field mapping → dry-run preview (row errors, duplicate summary, candidate review) → idempotent commit (and batch rollback), producing persistent contacts, companies, leads with provenance and an activity timeline; leads are listed, opened, assigned and moved through a pipeline.

**Architecture:** New module `crm` (companies, contacts, lead_sources, leads, pipeline_stages, activities) and module `lead_imports` (lead_imports, lead_import_rows; parsing, normalisation, dedupe, commit, rollback). The CSV is parsed at upload and stored as rows (JSONB) on the import — no raw file on disk. Dedupe is exact-first (email, phone, company domain) inside one tenant; a conservative fuzzy rule only proposes candidates for human review. Web adds `/leads`, `/leads/import`, `/leads/[id]`, `/pipeline`.

**Tech Stack:** adds `phonenumbers` (offline E.164 normalisation). Python `csv` module for parsing.

**Spec:** `docs/superpowers/specs/2026-12-11-stage-a-prototype-design.md`; source `docs/reference/compendium.txt`: Sprint P4 (P4-01…07, ~5224), P4 roadmap (~5016), FR-LEAD-001/002/006 (~1355), FR-CRM-001/003 (~1368), Lead & CRM engine (~3925: import pipeline, identity/dedupe, stages, acceptance), data quality (~2920), data model (~2685), API catalogue (~3066), UX-010/011/012/014 (~3388).

## Global Constraints

- Requirement IDs in tests/docstrings: FR-LEAD-001, FR-LEAD-002, FR-LEAD-006, FR-CRM-001, FR-CRM-003.
- CSV: UTF-8 (BOM allowed), delimiter sniffed among `, ; \t`, max 2 MiB (413 `FILE_TOO_LARGE`), max 5,000 data rows (422 `TOO_MANY_ROWS`), header row required and non-empty, ≤ 50 columns; non-UTF-8 or binary → 422 `UNSUPPORTED_FILE_TYPE`; empty → 422 `EMPTY_FILE`. Values are stored and shown as text, never evaluated (formula-like values are kept verbatim and flagged `formula_like` in the row report).
- Target fields: `full_name` (required), `email`, `phone`, `title`, `company_name`, `company_domain`, `country`, `notes`. A row needs `full_name` and at least one of `email`/`phone`. Mapping is `{field: column_header}`; each column maps to at most one field; `full_name` must be mapped (422 `MAPPING_INVALID`). Header auto-suggestion by case/space-insensitive synonyms.
- Normalisation: email via `email_validator` (lower-cased); phone via `phonenumbers` → E.164, default region = row country, else tenant `region_code`; company domain lower-cased, scheme/`www.`/path stripped, must contain a dot; country ISO-2 uppercase; names trimmed, internal whitespace collapsed, Unicode preserved. Invalid values → row error codes `EMAIL_INVALID`, `PHONE_INVALID`, `DOMAIN_INVALID`, `COUNTRY_INVALID`, `NAME_REQUIRED`, `CONTACT_METHOD_REQUIRED`, `VALUE_TOO_LONG` (> 300 chars; notes > 2,000).
- Row outcomes (dry-run and commit use the same function): `new`, `invalid`, `duplicate_existing` (exact email or phone match with a contact in the same tenant → skipped, report links the existing lead), `duplicate_in_file` (same normalised email/phone as an earlier valid row → skipped), `review` (no exact match, but same normalised name — case/accent/space-insensitive — and same company domain or normalised company name as an existing contact or earlier row → needs a decision `create` | `skip`). Commit with undecided `review` rows → 409 `IMPORT_NEEDS_REVIEW`. Never auto-merge.
- Import `status`: `uploaded` → `previewed` → `committed` | `rolled_back` | `cancelled`. Changing the mapping re-runs the dry-run. Commit is idempotent: a second commit of a committed import returns the stored report and creates nothing (import row locked `FOR UPDATE`). Re-uploading a file whose SHA-256 matches a committed import in the tenant shows warning `SAME_FILE_ALREADY_IMPORTED`; its rows come out `duplicate_existing` anyway.
- Commit creates per `new`/`review:create` row: company (reuse by exact `domain_norm`, else exact normalised name, else create), contact, lead (stage `new`, owner = importer, `business_id` from the import if given), activity `lead.imported`. One `lead_sources` row per import: `source_type='csv_import'`, `provider='csv'`, `collected_at`, `provenance_json={import_id, filename, sha256, row_count, mapping}`; each lead stores `source_id` and `source_ref='row <n>'` (FR-LEAD-002).
- Rollback (`POST /leads/imports/{id}/rollback`, committed only): deletes leads created by that import whose stage is still `new` and that have no activities except `lead.imported`; then contacts/companies created by it that nothing else references; reports kept/removed counts; status `rolled_back`.
- Pipeline: per-tenant default stages created on first use (codes/labels in order): new New, researched Researched, qualified Qualified, contacted Contacted, engaged Engaged, discovery Discovery, meeting Meeting/Demo, opportunity Opportunity, proposal Proposal/Negotiation, won Won, lost Lost, nurture Nurture. Any → any move in P4; every stage or owner change writes an activity (FR-CRM-003). Configurable stages, opportunities and tasks are later sprints.
- Uniqueness per tenant: contact `email_norm` (partial), contact `phone_e164` (partial), company `domain_norm` (partial), lead `contact_id` (one lead per contact). Cross-tenant matching never happens.
- Permissions: `lead.read` all roles; `lead.write` owner, admin, sales_manager, sales_member; `lead.import` owner, admin, sales_manager. Owner assignment only to members of the same tenant (else 422 `OWNER_INVALID`).
- Activities are append-only: `entity_type`, `entity_id`, `activity_type`, `actor_type` (user|system), `actor_id`, `occurred_at`, `summary`, `ref_id`, `details` JSONB.

## Review Focus

1. CSV with BOM, semicolons, quoted commas/newlines, blank trailing lines, header case/space variants → parsed and auto-mapped correctly; `=HYPERLINK(...)` kept as text. Task 2.
2. Same email in different case/whitespace twice in a file plus already in the DB → one lead total; the rest reported as duplicates with row numbers. Task 3.
3. Commit pressed twice / two concurrent commits → exactly one set of leads and one `lead.imported` activity per lead. Task 3.
4. Tenant B imports a row whose email exists only in tenant A → created as `new` in B; nothing about A is revealed. Task 3.
5. Latin-1 file or binary renamed `.csv` → 422 with a clear message; Devanagari/accented names preserved exactly. Task 2.

---

### Task 1: CRM schema, pipeline, leads API, timeline (P4-01, P4-06 API)
**Files:** `app/modules/crm/{models,schemas,normalize,service,routes}.py`, migration `0008_p4_crm.py`, permissions, conftest truncation.
**Interfaces:** `normalize.email(s) -> str | None` (raises `ValueError`), `normalize.phone(s, region) -> str`, `normalize.domain(s) -> str`, `normalize.name_key(s) -> str`; `service.ensure_pipeline(db, tenant_id) -> list[PipelineStage]`; `service.record_activity(db, tenant_id, entity_type, entity_id, activity_type, actor_id, summary, ref_id=None, details=None)`. Routes: `GET /pipeline/stages`; `GET/POST /leads` (list: `q`, `stage`, `owner_id`, `source_id`, `limit`≤100, `offset`; create: manual lead with contact/company fields → 409 `DUPLICATE_CONTACT` with `existing_lead_id`); `GET/PATCH /leads/{id}` (stage_code, owner_id); `GET /leads/{id}/timeline`; `GET /contacts`, `GET /companies`.
- [ ] RED: normalisation tables; manual create → lead in stage new + `lead.created` activity; duplicate email (case-insensitive) → 409; stage change and owner change → activities in timeline order; owner from another tenant → 422; analyst cannot write; cross-tenant 404; list search/filter/pagination.
- [ ] GREEN; commit.

### Task 2: CSV upload, parsing, mapping, validation, dry-run (P4-02, P4-03)
**Files:** `app/modules/lead_imports/{models,parsing,validation,schemas,service,routes}.py`, migration `0009_p4_lead_imports.py`.
**Interfaces:** `parse_csv(data: bytes) -> ParsedCsv(headers, rows, delimiter)` (raises `AppError`); `suggest_mapping(headers) -> dict[str,str]`; `validate_row(raw: dict[str,str], mapping, default_region) -> RowCheck(values, errors, formula_like)`. Routes: `POST /leads/imports` (multipart file, business_id?) → 201 `{id, status: uploaded, headers, suggested_mapping, sample_rows, row_count, warnings}`; `PUT /leads/imports/{id}/mapping` → dry-run → `previewed` with summary `{total, new, invalid, duplicate_existing, duplicate_in_file, review}`; `GET /leads/imports/{id}` (summary); `GET /leads/imports/{id}/rows?outcome=` (row reports, paginated); `GET /leads/imports`.
- [ ] RED: Review Focus 1 and 5; size/row/column caps; mapping validation; per-row error codes; sales_member 403; cross-tenant 404.
- [ ] GREEN; commit.

### Task 3: Dedupe, candidate review, idempotent commit, rollback (P4-04, P4-05)
**Interfaces:** `classify(db, tenant_id, checks) -> list[outcome]`; routes `PATCH /leads/imports/{id}/rows/{row_no}` `{decision: create|skip}`; `POST /leads/imports/{id}/commit`; `POST /leads/imports/{id}/rollback`; `POST /leads/imports/{id}/cancel`.
- [ ] RED: Review Focus 2, 3 (sequential double commit + two threads), 4; review rows block commit until decided; `create` decision creates a second contact, `skip` does not; provenance on every lead; company reuse by domain; same-file warning; rollback removes untouched leads and keeps a moved one; commit after rollback → 409.
- [ ] GREEN; commit.

### Task 4: Synthetic dataset, seed and reset (P4-07)
**Files:** `scripts/gen_demo_leads.py` (deterministic), `seed_data/leads/{northstar,brightpath}.csv` (~30 rows each), `seed_data/leads/demo-mixed-100.csv` (100 rows: valid, invalid, in-file and existing duplicates, review candidates, Unicode names, an injection string, a formula-like value); seed imports each business CSV through the import service (idempotent by file checksum) and moves a few leads along the pipeline with activities.
- [ ] RED: seed test — leads exist per tenant with provenance, re-seed creates nothing new; mixed-100 dry-run report counts match the generator's expected counts.
- [ ] GREEN; commit.

### Task 5: Web — import wizard, lead list, lead detail, pipeline (P4-06)
**Files:** `src/features/leads/*`, `src/app/(workspace)/leads/{page,import/page,[id]/page}.tsx`, `src/app/(workspace)/pipeline/page.tsx`, nav links, E2E `e2e/leads.spec.ts`.
- Import wizard: upload → mapping selects (pre-filled) → preview (summary cards, filter by outcome, row errors in words, review decisions) → commit → report with links; rollback button on the report.
- Lead list: search, stage filter, columns name/company/stage/owner/source; detail: contact, company, provenance (file, row, date), stage and owner selects, timeline; pipeline: columns per stage with cards and an accessible "Move to" select.
- [ ] E2E: register → upload a mixed CSV → fix mapping → preview shows counts → decide review row → commit → report → lead list shows leads → open lead → change stage → timeline shows it → pipeline shows card in the new column.
- [ ] vitest for mapping/summary helpers; typecheck, lint, build; commit.

### Task 6: Sprint exit
- [ ] `make migrate seed`; browser check both tenants (import demo-mixed-100, report correct, pipeline); `make lint test e2e check-secrets`; README P4 done; commit.
