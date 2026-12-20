#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

load_env
require_cmd docker

COMMAND="${1:-}"
BACKEND_DIR="${PLATFORM_BACKEND_DIR:-$REPO_ROOT/../replikate-platform-backend}"

if [[ -z "$COMMAND" ]]; then
  echo "Usage: $0 current|upgrade|bootstrap|downgrade-one" >&2
  exit 1
fi

if [[ ! -d "$BACKEND_DIR" ]]; then
  echo "Platform backend repo not found: $BACKEND_DIR" >&2
  exit 1
fi

if [[ ! -f "$BACKEND_DIR/alembic.ini" ]]; then
  echo "Alembic config not found: $BACKEND_DIR/alembic.ini" >&2
  echo "Migrations are owned by replikate-platform-backend. Scaffold Alembic there first." >&2
  exit 1
fi

run_alembic() {
  local alembic_args=("$@")
  if command -v uv >/dev/null 2>&1 && [[ -f "$BACKEND_DIR/pyproject.toml" ]]; then
    mkdir -p "$REPO_ROOT/.cache/uv"
    (cd "$BACKEND_DIR" && DATABASE_URL="${DATABASE_URL:-}" UV_CACHE_DIR="${UV_CACHE_DIR:-$REPO_ROOT/.cache/uv}" uv run alembic "${alembic_args[@]}")
  else
    require_cmd alembic
    (cd "$BACKEND_DIR" && DATABASE_URL="${DATABASE_URL:-}" alembic "${alembic_args[@]}")
  fi
}

seed_super_admin() {
  if [[ -z "${SUPER_ADMIN_EMAIL:-}" || -z "${SUPER_ADMIN_PASSWORD:-}" ]]; then
    echo "Set SUPER_ADMIN_EMAIL and SUPER_ADMIN_PASSWORD in $ENV_FILE or the shell." >&2
    exit 1
  fi

  if command -v uv >/dev/null 2>&1 && [[ -f "$BACKEND_DIR/pyproject.toml" ]]; then
    mkdir -p "$REPO_ROOT/.cache/uv"
    (
      cd "$BACKEND_DIR"
      DATABASE_URL="${DATABASE_URL:-}" \
        UV_CACHE_DIR="${UV_CACHE_DIR:-$REPO_ROOT/.cache/uv}" \
        SUPER_ADMIN_EMAIL="${SUPER_ADMIN_EMAIL}" \
        SUPER_ADMIN_PASSWORD="${SUPER_ADMIN_PASSWORD}" \
        SUPER_ADMIN_COMPANY_NAME="${SUPER_ADMIN_COMPANY_NAME:-}" \
        SUPER_ADMIN_COUNTRY="${SUPER_ADMIN_COUNTRY:-}" \
        SUPER_ADMIN_RESET_PASSWORD="${SUPER_ADMIN_RESET_PASSWORD:-false}" \
        uv run python scripts/create_super_admin.py
    )
  else
    require_cmd python3
    (
      cd "$BACKEND_DIR"
      DATABASE_URL="${DATABASE_URL:-}" \
        SUPER_ADMIN_EMAIL="${SUPER_ADMIN_EMAIL}" \
        SUPER_ADMIN_PASSWORD="${SUPER_ADMIN_PASSWORD}" \
        SUPER_ADMIN_COMPANY_NAME="${SUPER_ADMIN_COMPANY_NAME:-}" \
        SUPER_ADMIN_COUNTRY="${SUPER_ADMIN_COUNTRY:-}" \
        SUPER_ADMIN_RESET_PASSWORD="${SUPER_ADMIN_RESET_PASSWORD:-false}" \
        python3 scripts/create_super_admin.py
    )
  fi
}

case "$COMMAND" in
  current)
    run_alembic current
    ;;
  upgrade)
    "$REPO_ROOT/scripts/check-platform-backend-schema.sh"
    run_alembic upgrade head
    ;;
  bootstrap)
    "$REPO_ROOT/scripts/check-platform-backend-schema.sh"
    run_alembic upgrade head
    seed_super_admin
    ;;
  downgrade-one)
    confirm_or_exit "DOWNGRADE" "This runs alembic downgrade -1 against the configured database."
    run_alembic downgrade -1
    ;;
  *)
    echo "Unknown migration command: $COMMAND" >&2
    echo "Usage: $0 current|upgrade|bootstrap|downgrade-one" >&2
    exit 1
    ;;
esac
