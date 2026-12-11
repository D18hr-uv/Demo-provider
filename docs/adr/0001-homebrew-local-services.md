# ADR-0001: Homebrew local services instead of Docker for Stage A (for now)

- Status: Accepted (2026-12-11)
- Deciders: Founder

## Context
The PDF baseline runs PostgreSQL and Mailpit through Docker Compose. The development Mac has no Docker
runtime installed and had limited disk space at the time of decision.

## Decision
Run `postgresql@17` (+ `pgvector`) and `mailpit` as Homebrew services. `make setup` plus `scripts/db-setup.sh`
is the accepted equivalent of `docker compose up` for the P0 exit gate. `docker-compose.yml` is still
maintained but marked UNVERIFIED until a Docker runtime is available. Stage A "fresh clone" support targets macOS.

## Consequences
- No container isolation for local services; data lives in the Homebrew data directory.
- Revisit before Sprint P10: the browser demo worker needs container/network isolation.
- Windows/Linux setup scripts deferred.

## Amendment (2026-12-11, during P0)
- The pre-existing Homebrew was an unsupported Intel/Rosetta install at `/usr/local`. Native Apple Silicon
  Homebrew was installed at `/opt/homebrew`; project scripts call `/opt/homebrew/bin/brew` explicitly.
- `postgresql@18` is used instead of `@17` because Homebrew's `pgvector` bottle ships for PG 18/19 only.
- `scripts/db-setup.sh` enables the `vector` extension (as the local superuser) in `aisw_dev` and `aisw_test`.
