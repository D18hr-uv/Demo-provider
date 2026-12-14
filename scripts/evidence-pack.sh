#!/usr/bin/env bash
# P11-08: collect the investor evidence pack for the current commit into
# docs/investor/evidence/<sha>/ — commit, test results, the three-run summary, the capability
# matrix and the investor E2E video. Never copies .env or secrets.
#
#   bash scripts/evidence-pack.sh          # unit/integration tests + lint
#   bash scripts/evidence-pack.sh --e2e    # also the full browser E2E suite (stop `next dev` first)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SHA="$(git -C "$ROOT" rev-parse --short HEAD)"
OUT="$ROOT/docs/investor/evidence/$SHA"
mkdir -p "$OUT"
LOG="$OUT/logs"
mkdir -p "$LOG"

result() { if "$@"; then echo "passed"; else echo "FAILED"; fi; }

cd "$ROOT"
api=$(result bash -c "cd services/api && uv run pytest -q -p no:cacheprovider > '$LOG/pytest.log' 2>&1")
web=$(result bash -c "cd apps/web && npx vitest run > '$LOG/vitest.log' 2>&1")
lint=$(result bash -c "make lint > '$LOG/lint.log' 2>&1")
e2e="not run (pass --e2e)"
if [ "${1:-}" = "--e2e" ]; then
  e2e=$(result bash -c "make e2e > '$LOG/e2e.log' 2>&1")
fi
count() { grep -Eo "$2" "$1" 2>/dev/null | tail -1 || true; }

{
  echo "# Evidence pack — commit \`$SHA\`"
  echo
  echo "- Commit: \`$(git rev-parse HEAD)\` ($(git log -1 --format=%cs))"
  echo "- Collected: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Uncommitted changes: $(git status --porcelain | grep -vc '^??' || true)"
  echo
  echo "## Tests"
  echo
  echo "| Suite | Result | Count |"
  echo "|---|---|---|"
  echo "| API (pytest) | $api | $(count "$LOG/pytest.log" '[0-9]+ passed[^=]*') |"
  echo "| Web (vitest) | $web | $(count "$LOG/vitest.log" 'Tests +[0-9]+ passed') |"
  echo "| Lint, format, types | $lint | |"
  echo "| Browser E2E | $e2e | $(count "$LOG/e2e.log" '[0-9]+ passed') |"
  echo
  echo "## Contents"
  echo
  echo "- \`run-summary.md\` — the investor script three times from clean resets"
  echo "- \`capability-matrix.md\` — what is LOCAL_REAL, SIMULATED or PLANNED"
  echo "- \`investor-run.webm\` — the investor E2E recording (if present; not committed)"
  echo "- \`logs/\` — full test output (not committed)"
  echo
  echo "See also \`docs/investor/\`: script, runbook, architecture, roadmap, limitations."
} > "$OUT/README.md"

cp -f docs/investor/evidence/run-summary.md "$OUT/" 2>/dev/null || echo "(no run-summary.md: run make investor-run)" >> "$OUT/README.md"
cp -f docs/investor/capability-matrix.md "$OUT/"
cp -f docs/investor/evidence/investor-run.webm "$OUT/" 2>/dev/null || true

if grep -rIl -E "LIVEKIT_API_SECRET=|password_hash|BEGIN (RSA|EC|OPENSSH) PRIVATE KEY" "$OUT" \
     --exclude-dir=logs >/dev/null 2>&1; then
  echo "evidence pack contains something secret-looking; refusing" >&2
  exit 1
fi
echo "evidence pack: $OUT"
grep -E "^\| (API|Web|Lint|Browser)" "$OUT/README.md"
