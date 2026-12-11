# ADR-0002: Local adapters for knowledge ingestion (Sprint P3)

Status: accepted (Stage A prototype) · Date: 2026-12-12

## Context

The compendium requires malware scanning, extraction in a safe boundary, embeddings and hybrid
retrieval (FR-KNOW-001…009, P3-01…08). Stage A runs entirely on the founder's Mac, offline-capable,
with no paid providers.

## Decisions

1. **Malware scan — SIMULATED.** No scanner (e.g. ClamAV) is installed. Uploads are rejected if they
   contain the EICAR test signature; every source records `scan_mode = "SIMULATED"` and the UI says so.
   This is a capability-mode label, never a claim of real scanning. Replace with a real scanner before
   any non-synthetic document is accepted.
2. **Parser boundary — child process.** PDF/DOCX/TXT parsing runs in `extract_cli.py` via
   `python -I` with a whitelisted environment (no database URL, no API keys), a 30 s timeout and a
   5 MB output cap. It is not a sandbox against a hostile parser exploit (no seccomp/containers on
   macOS here); it limits blast radius and secret exposure.
3. **Embeddings — `HashingEmbedder` (LOCAL_REAL).** Deterministic feature hashing (256 dims) behind an
   `EmbeddingProvider` interface. Relevance comes mostly from Postgres full-text rank plus a coverage
   rule; a model-based provider can be added behind the same interface later.
4. **Retrieval — pgvector + full-text in one SQL query**, tenant filter first, approved/current version
   only, expiry respected; abstain unless score ≥ 0.30 and ≥ 50 % query-term coverage.
5. **Jobs — FastAPI background task + `make worker`.** Durable `knowledge_jobs` rows; a crash leaves
   jobs `QUEUED`, which `make worker` resumes. A real queue arrives with the workflow engine sprint.

## Consequences

Answers are extractive (no LLM). Scanned PDFs without a text layer fail with `NO_TEXT_EXTRACTED`
(OCR is FR-KNOW-004, Should). Revisit all five before Stage B.
