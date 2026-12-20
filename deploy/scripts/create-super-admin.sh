#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

load_env

BACKEND_DIR="${PLATFORM_BACKEND_DIR:-$REPO_ROOT/../replikate-platform-backend}"

if [[ ! -d "$BACKEND_DIR" ]]; then
  echo "Platform backend repo not found: $BACKEND_DIR" >&2
  exit 1
fi

if [[ -z "${SUPER_ADMIN_EMAIL:-}" || -z "${SUPER_ADMIN_PASSWORD:-}" ]]; then
  echo "Set SUPER_ADMIN_EMAIL and SUPER_ADMIN_PASSWORD in $ENV_FILE or the shell." >&2
  exit 1
fi

"$REPO_ROOT/scripts/migrate-platform-backend.sh" bootstrap
