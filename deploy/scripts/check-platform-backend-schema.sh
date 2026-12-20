#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

load_env

BACKEND_DIR="${PLATFORM_BACKEND_DIR:-$REPO_ROOT/../replikate-platform-backend}"
COMPAT_FILE="${BACKEND_SCHEMA_COMPAT_FILE:-$BACKEND_DIR/schema/compatibility.json}"

if [[ ! -d "$BACKEND_DIR" ]]; then
  echo "Platform backend repo not found: $BACKEND_DIR" >&2
  exit 1
fi

if [[ ! -f "$COMPAT_FILE" ]]; then
  echo "Missing backend schema compatibility file: $COMPAT_FILE" >&2
  echo "Deployment is blocked until platform backend declares DB compatibility." >&2
  echo "Expected a JSON file owned by replikate-platform-backend, for example:" >&2
  echo '{ "policy": "expand-contract", "compatibleWithOldRuntime": true, "allowsDestructiveMigrations": false }' >&2
  exit 1
fi

if ! grep -q '"policy"[[:space:]]*:[[:space:]]*"expand-contract"' "$COMPAT_FILE"; then
  echo "Schema compatibility file does not declare policy=expand-contract." >&2
  exit 1
fi

if ! grep -q '"compatibleWithOldRuntime"[[:space:]]*:[[:space:]]*true' "$COMPAT_FILE"; then
  echo "Schema compatibility file does not confirm old runtime compatibility." >&2
  exit 1
fi

if grep -q '"allowsDestructiveMigrations"[[:space:]]*:[[:space:]]*true' "$COMPAT_FILE"; then
  echo "Destructive migrations are blocked by default." >&2
  echo "Run contract/cleanup migrations manually after old workflow/runtime versions are drained." >&2
  exit 1
fi

echo "Backend schema compatibility check passed."
