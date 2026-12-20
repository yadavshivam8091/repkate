#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env

lock_dir="${TMPDIR:-/tmp}/replikate-backup.lock"
if ! mkdir "$lock_dir" 2>/dev/null; then
  echo "Another Replikate backup is already running." >&2
  exit 1
fi
trap 'rmdir "$lock_dir"' EXIT

"$SCRIPT_DIR/backup-now.sh"
latest_backup="$(find "$REPO_ROOT/${BACKUP_DIR:-backups}" -mindepth 1 -maxdepth 1 -type d | sort | tail -n 1)"
"$SCRIPT_DIR/verify-backup.sh" "$latest_backup"
"$SCRIPT_DIR/prune-backups.sh"

if [[ -n "${BACKUP_AGE_RECIPIENT:-}" ]]; then
  require_cmd age
  archive="$latest_backup.tar.gz"
  tar -C "$(dirname "$latest_backup")" -czf - "$(basename "$latest_backup")" \
    | age -r "$BACKUP_AGE_RECIPIENT" -o "$archive.age"
  rm -f "$archive"
fi

if [[ -n "${BACKUP_RCLONE_REMOTE:-}" ]]; then
  require_cmd rclone
  source_path="${latest_backup}.tar.gz.age"
  if [[ ! -f "$source_path" ]]; then
    echo "BACKUP_AGE_RECIPIENT is required before offsite upload." >&2
    exit 1
  fi
  rclone copy "$source_path" "$BACKUP_RCLONE_REMOTE"
fi
