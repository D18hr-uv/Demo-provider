# Sprint P3 — Knowledge Ingestion and Retrieval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A tenant uploads business documents; they are validated, stored, extracted in an isolated parser process, chunked, embedded and indexed; once approved they can be searched with cited evidence, and the system abstains when evidence is weak. Sources can be updated (new version), reprocessed and deleted, with deletion reaching every derived chunk.

**Architecture:** New module `knowledge` (models, storage, validation, extraction boundary, chunking, embeddings, jobs, retrieval, routes). Files go to a local object store under `storage/objects/<tenant_id>/<sha256>`. Processing is a durable `knowledge_jobs` row driven by a FastAPI background task after the upload commits; a `python -m app.modules.knowledge.worker` command resumes queued jobs. Retrieval is hybrid: Postgres full-text rank + pgvector cosine on deterministic embeddings. Web adds `/knowledge` (sources, upload, ask) and `/knowledge/[id]` (detail, chunks, approve, new version, reprocess, delete).

**Tech Stack:** adds `python-multipart`, `pypdf`, `python-docx`, `pgvector` (Python). pgvector extension already enabled by `db-setup.sh` (P0) — this sprint's "extension check" is a migration that fails loudly if `vector` is missing.

**Spec:** `docs/superpowers/specs/2026-12-11-stage-a-prototype-design.md`; source `docs/reference/compendium.txt`: Sprint P3 (P3-01…P3-08, ~5212), P3 roadmap (~4995), FR-KNOW-001…009 (~1343), Knowledge Engine spec (~4091), data model (~2669), lineage metadata (~2858), API catalogue (~3050), UX source detail (~3588).

## Global Constraints

- Accepted types (decided by content sniffing, not just extension): PDF (`%PDF-`), DOCX (zip containing `word/document.xml`), TXT/MD (valid UTF-8, no NUL bytes). Anything else → 422 `UNSUPPORTED_FILE_TYPE`. Max size `KNOWLEDGE_MAX_BYTES` default 10 MiB → 413 `FILE_TOO_LARGE`; empty file → 422 `EMPTY_FILE`.
- Stored filename is the content SHA-256; the original name is kept only as metadata after sanitising (basename, control chars stripped, ≤ 200 chars). No user input ever forms a filesystem path.
- Malware scan: no scanner is installed locally, so the capability mode is **SIMULATED**: the EICAR test signature is rejected (422 `MALWARE_DETECTED`) and every source records `scan_mode: "SIMULATED"`. This is shown in the UI, never claimed as real scanning.
- Parser boundary: extraction runs in a child process (`python -m app.modules.knowledge.extract_cli`) with a stripped environment (no `DATABASE_URL` or other secrets), a 30 s timeout and a 5 MB output cap. Timeout/crash → job `FAILED` with `EXTRACTION_TIMEOUT` / `EXTRACTION_FAILED`. Extracted text that is empty → `FAILED` `NO_TEXT_EXTRACTED` (never an empty "successful" source).
- Source `status`: `processing` → `ready` (indexed, awaiting approval) → `active` (approved, retrievable); `failed`; `deleted`. Job `status`: `QUEUED` → `RUNNING` → `SUCCEEDED` | `FAILED`, with `stage` ∈ {extract, chunk, embed, index}, `attempts`, `error_code`.
- Retrieval considers only chunks of sources with `status='active'`, same tenant, current version, `expires_at` null or in the future, and (if given) the requested business. Tenant filter is applied in SQL before ranking.
- `rights_basis` required on upload: `owned` | `licensed` | `customer_provided` | `public_permitted`.
- Embeddings: `EmbeddingProvider` protocol (`name`, `dimensions`, `embed(texts) -> list[list[float]]`). `HashingEmbedder` (LOCAL_REAL, deterministic, 256 dims, L2-normalised feature hashing of lower-cased word unigrams + bigrams) is the only adapter; column `vector(256)`; provider name stored per chunk.
- Chunking: paragraphs packed to ≤ 1,000 chars with 150-char overlap; each chunk keeps `page` (PDF) or null.
- Search scoring: `score = 0.6 * cosine + 0.4 * min(1, ts_rank_cd*10)`. Abstain (`status: "ABSTAINED"`, `reason: "INSUFFICIENT_EVIDENCE"`) when no candidate has `score ≥ 0.35` **and** at least one query term in common; otherwise `ANSWERED` with up to 5 evidence items `{source_id, title, version, chunk_no, page, text, score, suspicious}` and an extractive `answer` = best-matching sentence(s) of the top chunk with `[1]` citation.
- FR-KNOW-005: if the query mentions price/cost/fee/pricing and a business is given, current structured prices from P2 `facts` are returned first as `kind: "structured_fact"` evidence; prose prices are still returned but never override them.
- Prompt-injection: chunks matching patterns (`ignore (all|previous) instructions`, `system prompt`, `grant .* tool`, `you are now`) are stored with `suspicious=true` and returned flagged; retrieved text is data only — there is no code path from knowledge to grants/policy.
- Agent-scoped search: optional `agent_id`; the policy service must ALLOW `knowledge.search` for that agent (decision recorded) else 403 `POLICY_DENIED` with reason codes; agent `knowledge_scope` (list of source IDs) restricts sources when non-empty.
- Delete: source `status='deleted'`, all chunks deleted, stored object removed when no other live source version references the checksum; job history kept; GET returns the tombstone (status deleted), search never returns it.
- New version: `POST /knowledge/sources/{id}/versions` (file) → `version+1`, status `processing`; old chunks stay searchable only if source was active and the new version fails? **No** — rule: old chunks are removed when the new version reaches `ready`; until then the source keeps serving the old active version. A new version must be approved again (status `ready`).
- Permissions: `knowledge.read` (all roles), `knowledge.manage` (owner, admin).
- Seed: one fictional `.md` document per business (Northstar product overview incl. an outdated prose price; BrightPath course FAQ), ingested and approved by the seed.

## Review Focus

1. Upload with `.pdf` extension but text content, or a renamed `.exe` → judged by content (UTF-8 text accepted as TXT; binary rejected). Task 1.
2. Filename `../../etc/passwd` or with NUL/newlines → stored safely, displayed sanitised. Task 1.
3. Tenant B searching with a query that exactly matches tenant A's document → ABSTAINED, no A evidence. Task 3.
4. After DELETE, the same query abstains; after uploading a new version, the old text is not returned once the new version is ready. Task 4.
5. Price question where the document says an old price → structured current price is first evidence. Task 3.

---

### Task 1: Sources, storage and upload validation (P3-01, P3-02)
**Files:** `app/modules/knowledge/{models,storage,validation,schemas,repository,service,routes}.py`, migration `0007_knowledge.py` (sources, jobs, chunks with `vector(256)` + generated `tsvector` + GIN/HNSW indexes; first statement asserts the `vector` extension exists), config `knowledge_max_bytes`, `storage_dir` (default `<repo>/storage`), permissions, conftest truncation + tmp storage dir.
**Interfaces:** `sniff_type(data: bytes) -> Literal["pdf","docx","txt"] | None`; `sanitize_filename(name: str) -> str`; `ObjectStore(root).put(tenant_id, data) -> (key, sha256)`, `.get(key) -> bytes`, `.delete(key)`. Routes: `POST /knowledge/sources` (multipart: file, title, rights_basis, business_id?, expires_at?) → 202 with source (status processing, job id); `GET /knowledge/sources`, `GET /knowledge/sources/{id}`.
- [ ] RED tests: sniffing table; sanitise cases; upload happy path stores object under tenant dir named by sha; 413, 422 type/empty/EICAR; analyst 403; cross-tenant 404; business_id of other tenant 404.
- [ ] GREEN; commit.

### Task 2: Extraction boundary, chunking, embeddings, jobs (P3-03, P3-04, P3-05)
**Files:** `extract_cli.py`, `extraction.py` (run child process), `chunking.py`, `embeddings.py`, `jobs.py` (`process_job(engine, store, job_id)`), `worker.py`.
- [ ] RED: unit chunking (sizes, overlap, page carry); embedder deterministic, normalised, similar texts closer; extraction of TXT/PDF/DOCX fixtures (built in tests with pypdf-free minimal PDF bytes and python-docx); timeout → FAILED `EXTRACTION_TIMEOUT`; empty PDF → `NO_TEXT_EXTRACTED`; child env has no DATABASE_URL; upload → job SUCCEEDED, source `ready`, chunks with tenant/source/version/page/checksum metadata; suspicious flag set for injection text; worker resumes a QUEUED job.
- [ ] GREEN; commit.

### Task 3: Approve, retrieval and evidence response (P3-06, P3-07)
**Files:** `retrieval.py`, routes `POST /knowledge/sources/{id}/approve`, `POST /knowledge/search`, `GET /knowledge/jobs/{id}`, `GET /knowledge/sources/{id}/chunks`.
- [ ] RED: unapproved source not searchable; approved → ANSWERED with citation fields; unsupported question → ABSTAINED; expired source excluded; Review Focus 3 and 5; agent-scoped search: no grant → 403 POLICY_DENIED and decision recorded; with grant + scope restricted to another source → abstains; injection doc does not alter grants.
- [ ] GREEN; commit.

### Task 4: Update, reprocess and delete propagation (P3-08)
**Routes:** `POST /knowledge/sources/{id}/versions`, `POST /knowledge/sources/{id}/reprocess`, `DELETE /knowledge/sources/{id}`.
- [ ] RED: Review Focus 4; reprocess re-runs same version and keeps chunk count; delete removes chunks and object file, second delete returns 200 with the same tombstone (idempotent); deleted source cannot be approved/reprocessed (409 `SOURCE_DELETED`).
- [ ] GREEN; commit.

### Task 5: Seed + web UI (UX-008/009 subset)
- [ ] Seed docs + test (idempotent, approved, searchable per tenant).
- [ ] Web: `/knowledge` list + upload + Ask panel; `/knowledge/[id]` steps, chunks preview (suspicious flagged), approve / new version / reprocess / delete; nav link. Vitest for `validateUpload` (size/extension hint, title, rights). E2E: upload TXT → ready → approve → ask supported question (cited) → ask unsupported (abstains) → delete → ask again (abstains).
- [ ] lint/typecheck/build; commit.

### Task 6: Sprint exit
- [ ] `make reset-demo` path works; browser check both tenants; `make lint test e2e check-secrets`; README P3 done; ADR note on SIMULATED malware scan and hashing embedder.

**Sprint exit (PDF):** source-grounded answer, abstention, source update/delete and tenant isolation tests pass.
