#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

load_env
require_cmd docker
require_local_restore_target

backup_dir="${1:-}"
if [[ -z "$backup_dir" ]]; then
  echo "Usage: $0 backups/YYYYMMDD-HHMMSS" >&2
  exit 1
fi

if [[ "$backup_dir" != /* ]]; then
  backup_dir="$REPO_ROOT/$backup_dir"
fi

postgres_dump="$backup_dir/postgres.dump"
if [[ ! -f "$postgres_dump" ]]; then
  echo "Missing Postgres dump: $postgres_dump" >&2
  exit 1
fi

confirm_or_exit "RESTORE_POSTGRES" "This replaces the local Postgres database '${POSTGRES_DB:-replikate}' from $postgres_dump."

compose exec -T postgres psql \
  -U "${POSTGRES_USER:-replikate}" \
  -d postgres \
  -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='${POSTGRES_DB:-replikate}' AND pid <> pg_backend_pid();" >/dev/null

compose exec -T postgres dropdb \
  -U "${POSTGRES_USER:-replikate}" \
  --if-exists "${POSTGRES_DB:-replikate}"

compose exec -T postgres createdb \
  -U "${POSTGRES_USER:-replikate}" \
  "${POSTGRES_DB:-replikate}"

compose exec -T postgres pg_restore \
  -U "${POSTGRES_USER:-replikate}" \
  -d "${POSTGRES_DB:-replikate}" < "$postgres_dump"

echo "Postgres restore complete."
