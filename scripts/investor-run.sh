#!/usr/bin/env bash
# P11-05: run the investor script end to end N times in a row (default 3), each from a clean
# reset of the TEST database (aisw_test) — never the dev database. Stops at the first failure and
# writes docs/investor/evidence/run-summary.md.
#
# Needs: Postgres and Mailpit running (make services). Uses its own ports (API 8100, web 3100,
# LiveKit 7890, sample product 8310). Stop any `next dev` already running from apps/web first:
# Next.js allows only one dev server per folder.
set -euo pipefail

RUNS="${1:-3}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/docs/investor/evidence"
SUMMARY="$OUT/run-summary.md"
mkdir -p "$OUT"
SHA="$(git -C "$ROOT" rev-parse --short HEAD)"
DIRTY="$(git -C "$ROOT" status --porcelain | { grep -v '^??' || true; } | wc -l | tr -d ' ')"

{
  echo "# Investor run — repeatability"
  echo
  echo "- Commit: \`$SHA\`$([ "$DIRTY" != 0 ] && echo " (with $DIRTY uncommitted changes)")"
  echo "- Started: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "- Each run: truncate the test database, seed the synthetic businesses, run"
  echo "  \`apps/web/e2e/investor.spec.ts\` (the 10-minute investor script)."
  echo
  echo "| Run | Result | Seconds |"
  echo "|---|---|---|"
} > "$SUMMARY"

passed=0
for i in $(seq 1 "$RUNS"); do
  start=$(date +%s)
  if (cd "$ROOT/apps/web" && npx playwright test --project investor --no-deps \
        > "$OUT/run-$i.log" 2>&1); then
    result="passed"; passed=$((passed + 1))
  else
    result="FAILED (see run-$i.log)"
  fi
  echo "| $i | $result | $(( $(date +%s) - start )) |" >> "$SUMMARY"
  echo "investor run $i/$RUNS: $result"
  [ "$result" = "passed" ] || break
done

echo >> "$SUMMARY"
echo "**$passed of $RUNS consecutive clean runs passed.**" >> "$SUMMARY"
cp -f "$(ls -t "$ROOT"/apps/web/test-results/*/video.webm 2>/dev/null | head -1)" \
  "$OUT/investor-run.webm" 2>/dev/null || true
[ "$passed" = "$RUNS" ]
