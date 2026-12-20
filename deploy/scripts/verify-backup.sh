#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

require_cmd shasum
backup_dir="${1:?Usage: scripts/verify-backup.sh backups/YYYYMMDD-HHMMSS}"
backup_dir="$(cd "$backup_dir" && pwd)"

for required in backup-manifest.json checksums.sha256 postgres.dump minio; do
  if [[ ! -e "$backup_dir/$required" ]]; then
    echo "Backup is missing: $required" >&2
    exit 1
  fi
done

(cd "$backup_dir" && shasum -a 256 -c checksums.sha256)
if [[ ! -s "$backup_dir/postgres.dump" ]]; then
  echo "Postgres dump is empty." >&2
  exit 1
fi

echo "Backup verified: $backup_dir"
