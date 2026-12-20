#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

load_env
require_cmd docker

timestamp="$(date -u +%Y%m%d-%H%M%S)"
backup_root="$REPO_ROOT/${BACKUP_DIR:-backups}/$timestamp"
postgres_dump="$backup_root/postgres.dump"
minio_backup="$backup_root/minio"

mkdir -p "$backup_root" "$minio_backup"

echo "Creating Postgres backup: $postgres_dump"
compose exec -T postgres pg_dump \
  -U "${POSTGRES_USER:-replikate}" \
  -d "${POSTGRES_DB:-replikate}" \
  -Fc > "$postgres_dump"

echo "Mirroring MinIO bucket: ${MINIO_BUCKET:-replikate-local-artifacts}"
compose --profile tools run --rm -T \
  --entrypoint sh \
  -v "$minio_backup:/backup" \
  minio-client \
  -c 'mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null &&
      mkdir -p "/backup/$MINIO_BUCKET" &&
      if mc ls "local/$MINIO_BUCKET" >/dev/null 2>&1; then
        mc mirror "local/$MINIO_BUCKET" "/backup/$MINIO_BUCKET";
      else
        echo "Bucket does not exist yet: $MINIO_BUCKET";
      fi'

(
  cd "$backup_root"
  find . -type f ! -name checksums.sha256 -print0 | sort -z | xargs -0 shasum -a 256 > checksums.sha256
)

cat > "$backup_root/backup-manifest.json" <<MANIFEST
{
  "createdAtUtc": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "backupDir": "$backup_root",
  "postgres": {
    "database": "${POSTGRES_DB:-replikate}",
    "dump": "postgres.dump"
  },
  "minio": {
    "endpoint": "${MINIO_ENDPOINT:-http://localhost:9000}",
    "bucket": "${MINIO_BUCKET:-replikate-local-artifacts}",
    "path": "minio/${MINIO_BUCKET:-replikate-local-artifacts}"
  },
  "valkey": {
    "backedUp": false,
    "reason": "Valkey/Redis Streams are transport, not durable source of truth in V1."
  },
  "checksums": "checksums.sha256"
}
MANIFEST

echo "Backup complete: $backup_root"
