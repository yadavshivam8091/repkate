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

minio_source="$backup_dir/minio/${MINIO_BUCKET:-replikate-local-artifacts}"
if [[ ! -d "$minio_source" ]]; then
  echo "Missing MinIO backup directory: $minio_source" >&2
  exit 1
fi

confirm_or_exit "RESTORE_MINIO" "This replaces local MinIO bucket '${MINIO_BUCKET:-replikate-local-artifacts}' from $minio_source."

compose --profile tools run --rm -T \
  --entrypoint sh \
  -v "$minio_source:/restore:ro" \
  minio-client \
  -c 'mc alias set local http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD" >/dev/null &&
      mc mb -p "local/$MINIO_BUCKET" >/dev/null 2>&1 || true &&
      mc rm --recursive --force "local/$MINIO_BUCKET" >/dev/null 2>&1 || true &&
      mc mirror /restore "local/$MINIO_BUCKET"'

echo "MinIO restore complete."
