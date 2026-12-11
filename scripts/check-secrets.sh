#!/usr/bin/env bash
# Fails if tracked (or staged) files contain env files or likely secrets.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
fail=0

files=$(git ls-files --cached)
if echo "$files" | grep -E '(^|/)\.env($|\.)' | grep -v -E '\.env\.example$'; then
  echo "check-secrets: env file is tracked (see above)"; fail=1
fi

pattern='sk-ant-[A-Za-z0-9_-]{10,}|sk-[A-Za-z0-9]{32,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY-----|xox[baprs]-[A-Za-z0-9-]{10,}|ghp_[A-Za-z0-9]{30,}'
hits=$(git grep -n -I -E "$pattern" -- ':!scripts/check-secrets.sh' ':!*.lock' ':!*package-lock.json' ':!docs/reference/*' || true)
if [ -n "$hits" ]; then
  echo "$hits"; echo "check-secrets: possible secret found (see above)"; fail=1
fi

[ "$fail" -eq 0 ] && echo "check-secrets: ok"
exit "$fail"
