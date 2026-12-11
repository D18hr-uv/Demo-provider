#!/usr/bin/env bash
# Idempotent local database setup (ADR-0001). Safe to run repeatedly.
set -euo pipefail

BREW="${BREW:-/opt/homebrew/bin/brew}"
PG_FORMULA="postgresql@18"
PG_BIN="$("$BREW" --prefix "$PG_FORMULA")/bin"
PGHOST="${PGHOST:-localhost}"
PGPORT="${PGPORT:-5432}"
ROLE="aisw"
PASSWORD="aisw_local_only"   # local prototype only; never used outside this machine

if ! "$PG_BIN/pg_isready" -h "$PGHOST" -p "$PGPORT" -q; then
  echo "Starting $PG_FORMULA..."
  "$BREW" services start "$PG_FORMULA" >/dev/null
  for _ in $(seq 1 20); do
    "$PG_BIN/pg_isready" -h "$PGHOST" -p "$PGPORT" -q && break
    sleep 0.5
  done
fi

psql_admin() { "$PG_BIN/psql" -h "$PGHOST" -p "$PGPORT" -d postgres -v ON_ERROR_STOP=1 -qtAc "$1"; }

if [ "$(psql_admin "SELECT 1 FROM pg_roles WHERE rolname='$ROLE'")" = "1" ]; then
  echo "role $ROLE already exists"
else
  psql_admin "CREATE ROLE $ROLE LOGIN PASSWORD '$PASSWORD'"
  echo "created role $ROLE"
fi

for DB in aisw_dev aisw_test; do
  if [ "$(psql_admin "SELECT 1 FROM pg_database WHERE datname='$DB'")" = "1" ]; then
    echo "database $DB already exists"
  else
    psql_admin "CREATE DATABASE $DB OWNER $ROLE"
    echo "created database $DB"
  fi
  # pgvector is needed from Sprint P3; enable it now as superuser (role aisw is not superuser).
  # VECTOR_EXT exists only so the failure path can be tested.
  if ! out=$("$PG_BIN/psql" -h "$PGHOST" -p "$PGPORT" -d "$DB" -v ON_ERROR_STOP=1 -q \
      -c "CREATE EXTENSION IF NOT EXISTS ${VECTOR_EXT:-vector}" 2>&1); then
    echo "$out" >&2
    echo "db-setup: failed to enable extension ${VECTOR_EXT:-vector} in $DB" >&2
    exit 1
  fi
done
echo "db-setup: ok"
