# Contributing

- Work on a branch: `feat/<story-id>-short-name`, `fix/...`, `docs/...`.
- Reference requirement/story IDs (e.g. `P0-03`, `FR-LEAD-001`) in commits, tests and PRs.
- Test first: write the failing test, watch it fail, then implement.
- Before committing: `make lint test check-secrets`.
- A task is done only when its acceptance criteria, tests, docs and evidence pass.
- Every capability is labelled `LOCAL_REAL`, `SANDBOX_REAL`, `SIMULATED`, `LIVE_PRODUCTION`, `PLANNED` or `DISABLED`.
- Implementation that differs from the spec needs an ADR in `docs/adr/`.
