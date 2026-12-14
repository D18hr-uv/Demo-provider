# Investor run — repeatability

- Commit: `2b08a0a`
- Started: 2026-12-14T03:38:32Z
- Each run: truncate the test database, seed the synthetic businesses, run
  `apps/web/e2e/investor.spec.ts` (the 10-minute investor script).

| Run | Result | Seconds |
|---|---|---|
| 1 | passed | 54 |
| 2 | passed | 57 |
| 3 | passed | 54 |

**3 of 3 consecutive clean runs passed.**
