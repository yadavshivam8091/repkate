#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env

retention_days="${BACKUP_RETENTION_DAYS:-30}"
backup_root="$REPO_ROOT/${BACKUP_DIR:-backups}"
if [[ ! "$retention_days" =~ ^[0-9]+$ ]] || (( retention_days < 1 )); then
  echo "BACKUP_RETENTION_DAYS must be a positive integer." >&2
  exit 1
fi
if [[ ! -d "$backup_root" ]]; then
  exit 0
fi

find "$backup_root" -mindepth 1 -maxdepth 1 -type d -mtime "+$retention_days" -print -exec rm -rf -- {} +
