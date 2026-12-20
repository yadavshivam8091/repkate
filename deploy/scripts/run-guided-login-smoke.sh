#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DEPLOYMENT_DIR=$(cd "${SCRIPT_DIR}/.." && pwd)
WORKSPACE_DIR=$(cd "${DEPLOYMENT_DIR}/.." && pwd)
BACKEND_DIR=${PLATFORM_BACKEND_DIR:-"${WORKSPACE_DIR}/replikate-platform-backend"}
RUNTIME_DIR=${RUNTIME_CONTROL_PLANE_DIR:-"${WORKSPACE_DIR}/replikate-runtime-control-plane"}
BACKEND_URL=${BACKEND_URL:-http://127.0.0.1:8000}
DATABASE_URL=${DATABASE_URL:-postgresql+asyncpg://replikate:replikate_dev@127.0.0.1:5432/replikate}
QUEUE_URL=${QUEUE_URL:-redis://127.0.0.1:6379/0}
RUNTIME_API_TOKEN=${RUNTIME_API_TOKEN:-local-runtime-token-change-me}
RUNTIME_WORKSPACE_ROOT=${RUNTIME_WORKSPACE_ROOT:-/private/tmp/replikate-guided-login-workspaces}
STORAGE_BACKEND=${STORAGE_BACKEND:-s3}
STORAGE_S3_ENDPOINT_URL=${STORAGE_S3_ENDPOINT_URL:-http://127.0.0.1:9000}
STORAGE_S3_BUCKET=${STORAGE_S3_BUCKET:-replikate-local-artifacts}
STORAGE_S3_REGION=${STORAGE_S3_REGION:-us-east-1}
STORAGE_S3_ACCESS_KEY_ID=${STORAGE_S3_ACCESS_KEY_ID:-replikate}
STORAGE_S3_SECRET_ACCESS_KEY=${STORAGE_S3_SECRET_ACCESS_KEY:-replikate_dev_secret}
SMOKE_ID=$(date +%s)
TMP_DIR=$(mktemp -d /private/tmp/replikate-guided-login-smoke.XXXXXX)
BACKEND_PID=""

cleanup() {
  if [[ -n "${BACKEND_PID}" ]]; then
    kill "${BACKEND_PID}" >/dev/null 2>&1 || true
    wait "${BACKEND_PID}" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT INT TERM

require_file() {
  if [[ ! -e "$1" ]]; then
    echo "Required path is missing: $1" >&2
    exit 1
  fi
}

wait_for_health() {
  local attempt
  for attempt in $(seq 1 30); do
    if curl --max-time 2 -fsS "${BACKEND_URL}/health" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "Backend failed to become healthy" >&2
  tail -n 100 "${TMP_DIR}/backend.log" >&2 || true
  return 1
}

require_file "${BACKEND_DIR}/.venv/bin/uvicorn"
require_file "${RUNTIME_DIR}/.venv/bin/python"

if [[ "${STORAGE_BACKEND}" == "s3" ]] && ! (
  cd "${BACKEND_DIR}" &&
    .venv/bin/python -c 'import aioboto3' >/dev/null 2>&1
); then
  echo "S3/MinIO smoke requires the backend s3 extra: uv sync --extra s3 --extra dev" >&2
  exit 1
fi

mkdir -p "${RUNTIME_WORKSPACE_ROOT}"
SECRETS_ENCRYPTION_KEY=$(
  "${BACKEND_DIR}/.venv/bin/python" -c \
    'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
)
PROFILE_ENCRYPTION_KEY_B64=$(
  "${RUNTIME_DIR}/.venv/bin/python" -c \
    'import base64, os; print(base64.b64encode(os.urandom(32)).decode())'
)

(
  cd "${BACKEND_DIR}"
  exec env \
    DATABASE_URL="${DATABASE_URL}" \
    QUEUE_BACKEND=redis \
    QUEUE_URL="${QUEUE_URL}" \
    RUNTIME_WORKSPACE_ROOT="${RUNTIME_WORKSPACE_ROOT}" \
    RUNTIME_API_TOKEN="${RUNTIME_API_TOKEN}" \
    STORAGE_BACKEND="${STORAGE_BACKEND}" \
    STORAGE_LOCAL_PATH="${TMP_DIR}/stored-profiles" \
    STORAGE_S3_ENDPOINT_URL="${STORAGE_S3_ENDPOINT_URL}" \
    STORAGE_S3_BUCKET="${STORAGE_S3_BUCKET}" \
    STORAGE_S3_REGION="${STORAGE_S3_REGION}" \
    STORAGE_S3_ACCESS_KEY_ID="${STORAGE_S3_ACCESS_KEY_ID}" \
    STORAGE_S3_SECRET_ACCESS_KEY="${STORAGE_S3_SECRET_ACCESS_KEY}" \
    STORAGE_S3_FORCE_PATH_STYLE=true \
    SECRETS_BACKEND=env \
    SECRETS_ENCRYPTION_KEY="${SECRETS_ENCRYPTION_KEY}" \
    .venv/bin/uvicorn replikate_backend.main:create_app \
      --factory --host 127.0.0.1 --port 8000
) >"${TMP_DIR}/backend.log" 2>&1 &
BACKEND_PID=$!

wait_for_health

EMAIL="guided-login-smoke-${SMOKE_ID}@example.com"
curl --max-time 10 -fsS -X POST "${BACKEND_URL}/api/v1/auth/register" \
  -H 'Content-Type: application/json' \
  --data "{\"account_type\":\"individual\",\"email\":\"${EMAIL}\",\"country\":\"IN\",\"password\":\"SmokePass123\",\"terms_accepted\":true,\"first_name\":\"Guided\",\"last_name\":\"Smoke\"}" \
  >"${TMP_DIR}/register.json"
TOKEN=$(jq -er '.access_token' "${TMP_DIR}/register.json")

curl --max-time 10 -fsS "${BACKEND_URL}/api/v1/auth/me" \
  -H "Authorization: Bearer ${TOKEN}" >"${TMP_DIR}/me.json"
ACCOUNT_ID=$(jq -er '.account.id' "${TMP_DIR}/me.json")

curl --max-time 10 -fsS -X POST "${BACKEND_URL}/api/v1/connect/sessions" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H 'Content-Type: application/json' \
  --data '{"portal_name":"gst-portal","credential_name":"gst-browser-profile","credential_type":"portal"}' \
  >"${TMP_DIR}/session.json"
SESSION_ID=$(jq -er '.id' "${TMP_DIR}/session.json")

curl --max-time 10 -fsS -X POST \
  "${BACKEND_URL}/api/v1/runtime/accounts/${ACCOUNT_ID}/guided-login/sessions/${SESSION_ID}/takeover/start" \
  -H "Authorization: Bearer ${RUNTIME_API_TOKEN}" >"${TMP_DIR}/takeover-start.json"

curl --max-time 10 -fsS \
  "${BACKEND_URL}/api/v1/runtime/accounts/${ACCOUNT_ID}/guided-login/sessions/${SESSION_ID}/takeover/status" \
  -H "Authorization: Bearer ${RUNTIME_API_TOKEN}" >"${TMP_DIR}/takeover-waiting.json"
jq -e '.status == "active" and .takeover_closed_at == null' \
  "${TMP_DIR}/takeover-waiting.json" >/dev/null

curl --max-time 10 -fsS -X POST \
  "${BACKEND_URL}/api/v1/connect/sessions/${SESSION_ID}/takeover/complete" \
  -H "Authorization: Bearer ${TOKEN}" >"${TMP_DIR}/takeover-complete.json"

curl --max-time 10 -fsS \
  "${BACKEND_URL}/api/v1/runtime/accounts/${ACCOUNT_ID}/guided-login/sessions/${SESSION_ID}/takeover/status" \
  -H "Authorization: Bearer ${RUNTIME_API_TOKEN}" >"${TMP_DIR}/takeover-closed.json"
jq -e '.status == "active" and .takeover_closed_at != null' \
  "${TMP_DIR}/takeover-closed.json" >/dev/null

(
  cd "${RUNTIME_DIR}"
  env \
    ACCOUNT_ID="${ACCOUNT_ID}" \
    SESSION_ID="${SESSION_ID}" \
    BACKEND_URL="${BACKEND_URL}" \
    RUNTIME_API_TOKEN="${RUNTIME_API_TOKEN}" \
    PROFILE_ENCRYPTION_KEY_B64="${PROFILE_ENCRYPTION_KEY_B64}" \
    STORAGE_BACKEND="${STORAGE_BACKEND}" \
    TMP_DIR="${TMP_DIR}" \
    .venv/bin/python - <<'PY'
import asyncio
import json
import os
from pathlib import Path

from replikate_runtime.adapters import BackendGuidedLoginProfileAdapter
from replikate_runtime.profile import BrowserProfileWorkspace, LocalProfileCipher


async def main() -> None:
    account_id = os.environ["ACCOUNT_ID"]
    session_id = os.environ["SESSION_ID"]
    temp_dir = Path(os.environ["TMP_DIR"])
    source_profile = temp_dir / "source-profile"
    restored_profile = temp_dir / "restored-profile"
    source_profile.mkdir(parents=True)
    expected = '{"account":"guided-login-smoke","authenticated":true}'
    (source_profile / "Preferences").write_text(expected, encoding="utf-8")

    workspace = BrowserProfileWorkspace(
        LocalProfileCipher.from_base64(os.environ["PROFILE_ENCRYPTION_KEY_B64"])
    )
    encrypted = workspace.snapshot_and_encrypt(source_profile)
    adapter = BackendGuidedLoginProfileAdapter(
        os.environ["BACKEND_URL"],
        os.environ["RUNTIME_API_TOKEN"],
    )
    saved = await adapter.complete_guided_login_profile(
        account_id=account_id,
        session_id=session_id,
        encrypted_bundle_b64=encrypted.encrypted_bundle_b64,
        checksum_sha256=encrypted.checksum_sha256,
        key_version=encrypted.key_version,
    )
    lease = await adapter.lease_profile(
        account_id=account_id,
        profile_ref=saved.profile_ref,
    )
    workspace.decrypt_and_restore(
        encrypted_bundle_b64=lease.encrypted_bundle_b64,
        profile_dir=restored_profile,
        expected_checksum_sha256=lease.checksum_sha256,
    )
    restored = (restored_profile / "Preferences").read_text(encoding="utf-8")
    if restored != expected:
        raise RuntimeError("Restored browser profile did not match source profile")
    print(
        json.dumps(
            {
                "status": "completed",
                "account_id": account_id,
                "session_id": session_id,
                "profile_ref": saved.profile_ref,
                "checksum_sha256": saved.checksum_sha256,
                "storage_backend": os.environ.get("STORAGE_BACKEND", "unknown"),
                "restored": True,
            },
            indent=2,
            sort_keys=True,
        )
    )


asyncio.run(main())
PY
)
