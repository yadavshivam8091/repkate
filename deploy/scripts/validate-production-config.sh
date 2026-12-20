#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"
load_env

failures=0

require_value() {
  local name="$1"
  if [[ -z "${!name:-}" ]]; then
    echo "Missing production setting: $name" >&2
    failures=$((failures + 1))
  fi
}

reject_value() {
  local name="$1"
  local rejected="$2"
  if [[ "${!name:-}" == "$rejected" ]]; then
    echo "Unsafe production value: $name must not be '$rejected'" >&2
    failures=$((failures + 1))
  fi
}

for name in DATABASE_URL RUNTIME_API_TOKEN JWT_SECRET_KEY STORAGE_S3_BUCKET; do
  require_value "$name"
done

reject_value RUNTIME_API_TOKEN "local-runtime-token-change-me"
reject_value JWT_SECRET_KEY "change-me-in-production-use-at-least-32-random-chars"

case "${SECRETS_BACKEND:-}" in
  vault)
    require_value VAULT_ADDR
    require_value VAULT_TOKEN
    require_value VAULT_TRANSIT_KEY
    ;;
  kms)
    require_value KMS_KEY_ID
    ;;
  *)
    echo "Production requires SECRETS_BACKEND=vault or SECRETS_BACKEND=kms" >&2
    failures=$((failures + 1))
    ;;
esac

if (( failures > 0 )); then
  echo "Production configuration validation failed with $failures error(s)." >&2
  exit 1
fi

echo "Production configuration validation passed."
