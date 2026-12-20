#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env
require_cmd docker
require_local_restore_target

backup_dir="${1:?Usage: scripts/restore-drill-postgres.sh backups/YYYYMMDD-HHMMSS}"
backup_dir="$(cd "$backup_dir" && pwd)"
"$SCRIPT_DIR/verify-backup.sh" "$backup_dir"

drill_db="replikate_restore_drill_$(date -u +%Y%m%d%H%M%S)"
cleanup() {
  compose exec -T postgres dropdb -U "${POSTGRES_USER:-replikate}" --if-exists "$drill_db" >/dev/null 2>&1 || true
}
trap cleanup EXIT

compose exec -T postgres createdb -U "${POSTGRES_USER:-replikate}" "$drill_db"
compose exec -T postgres pg_restore \
  -U "${POSTGRES_USER:-replikate}" \
  -d "$drill_db" \
  --clean --if-exists --no-owner --no-privileges < "$backup_dir/postgres.dump"
compose exec -T postgres psql \
  -U "${POSTGRES_USER:-replikate}" \
  -d "$drill_db" \
  -v ON_ERROR_STOP=1 \
  -c "SELECT count(*) AS restored_tables FROM pg_catalog.pg_tables WHERE schemaname = 'public';"

echo "Postgres restore drill passed: $backup_dir"
