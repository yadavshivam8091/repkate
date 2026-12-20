#!/usr/bin/env bash

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ENV_FILE="${ENV_FILE:-$REPO_ROOT/.env}"
if [[ ! -f "$ENV_FILE" ]]; then
  ENV_FILE="$REPO_ROOT/.env.example"
fi

load_env() {
  if [[ ! -f "$ENV_FILE" ]]; then
    echo "Missing env file: $ENV_FILE" >&2
    exit 1
  fi

  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
}

require_cmd() {
  if ! command -v "$1" >/dev/null 2>&1; then
    echo "Missing required command: $1" >&2
    exit 1
  fi
}

compose() {
  local compose_file_path="${COMPOSE_FILE_PATH:-$REPO_ROOT/${COMPOSE_FILE_NAME:-compose.local.yaml}}"

  if [[ ! -f "$compose_file_path" ]]; then
    echo "Missing compose file: $compose_file_path" >&2
    exit 1
  fi

  docker compose --env-file "$ENV_FILE" -f "$compose_file_path" "$@"
}

require_local_restore_target() {
  local host="${POSTGRES_HOST:-localhost}"
  local endpoint="${MINIO_ENDPOINT:-http://localhost:9000}"
  local allow="${ALLOW_NONLOCAL_RESTORE:-false}"

  if [[ "$allow" == "true" ]]; then
    return 0
  fi

  case "$host" in
    localhost|127.0.0.1|postgres) ;;
    *)
      echo "Refusing restore: POSTGRES_HOST is not local ($host)." >&2
      echo "Set ALLOW_NONLOCAL_RESTORE=true only if you are certain." >&2
      exit 1
      ;;
  esac

  case "$endpoint" in
    http://localhost:*|http://127.0.0.1:*|http://minio:*) ;;
    *)
      echo "Refusing restore: MINIO_ENDPOINT is not local ($endpoint)." >&2
      echo "Set ALLOW_NONLOCAL_RESTORE=true only if you are certain." >&2
      exit 1
      ;;
  esac
}

confirm_or_exit() {
  local expected="$1"
  local message="$2"

  if [[ "${REPLIKATE_ASSUME_YES:-false}" == "true" ]]; then
    return 0
  fi

  echo "$message"
  echo "Type $expected to continue:"
  read -r answer
  if [[ "$answer" != "$expected" ]]; then
    echo "Aborted."
    exit 1
  fi
}
