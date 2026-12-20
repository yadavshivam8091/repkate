#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DEPLOYMENT_DIR=$(cd "${SCRIPT_DIR}/.." && pwd)
WORKSPACE_DIR=$(cd "${DEPLOYMENT_DIR}/.." && pwd)
BACKEND_DIR=${PLATFORM_BACKEND_DIR:-"${WORKSPACE_DIR}/replikate-platform-backend"}
RUNTIME_DIR=${RUNTIME_CONTROL_PLANE_DIR:-"${WORKSPACE_DIR}/replikate-runtime-control-plane"}
BACKEND_URL=${BACKEND_URL:-http://127.0.0.1:8000}
DOWNLOAD_PORT=${DOWNLOAD_PORT:-8765}
DATABASE_URL=${DATABASE_URL:-postgresql+asyncpg://replikate:replikate_dev@127.0.0.1:5432/replikate}
QUEUE_URL=${QUEUE_URL:-redis://127.0.0.1:6379/0}
RUNTIME_API_TOKEN=${RUNTIME_API_TOKEN:-local-runtime-token-change-me}
RUNTIME_WORKSPACE_ROOT=${RUNTIME_WORKSPACE_ROOT:-/private/tmp/replikate-runtime-workspaces}
BROWSER_EXECUTABLE_PATH=${BROWSER_EXECUTABLE_PATH:-/Applications/Google Chrome.app/Contents/MacOS/Google Chrome}
SMOKE_ID=$(date +%s)
QUEUE_KEY_PREFIX=${QUEUE_KEY_PREFIX:-replikate:smoke:${SMOKE_ID}}
TMP_DIR=$(mktemp -d /private/tmp/replikate-runtime-smoke.XXXXXX)
BACKEND_PID=""
FILE_SERVER_PID=""
RUNTIME_PID=""

cleanup() {
  local pid
  for pid in "${RUNTIME_PID}" "${FILE_SERVER_PID}" "${BACKEND_PID}"; do
    if [[ -n "${pid}" ]]; then
      kill "${pid}" >/dev/null 2>&1 || true
      wait "${pid}" >/dev/null 2>&1 || true
    fi
  done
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
require_file "${BACKEND_DIR}/scripts/seed_runtime_smoke.py"
require_file "${RUNTIME_DIR}/.venv/bin/python"
require_file "${BROWSER_EXECUTABLE_PATH}"

mkdir -p "${RUNTIME_WORKSPACE_ROOT}" "${TMP_DIR}/serve"
printf '{"source":"replikate-runtime-smoke","status":"ok"}\n' \
  >"${TMP_DIR}/serve/report.json"

SECRETS_ENCRYPTION_KEY=$(
  "${BACKEND_DIR}/.venv/bin/python" -c \
    'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
)

(
  cd "${BACKEND_DIR}"
  exec env \
    DATABASE_URL="${DATABASE_URL}" \
    QUEUE_BACKEND=redis \
    QUEUE_URL="${QUEUE_URL}" \
    QUEUE_KEY_PREFIX="${QUEUE_KEY_PREFIX}" \
    RUNTIME_WORKSPACE_ROOT="${RUNTIME_WORKSPACE_ROOT}" \
    STORAGE_BACKEND=local \
    STORAGE_LOCAL_PATH="${TMP_DIR}/stored-artifacts" \
    RUNTIME_API_TOKEN="${RUNTIME_API_TOKEN}" \
    SECRETS_BACKEND=env \
    SECRETS_ENCRYPTION_KEY="${SECRETS_ENCRYPTION_KEY}" \
    .venv/bin/uvicorn replikate_backend.main:create_app \
      --factory --host 127.0.0.1 --port 8000
) >"${TMP_DIR}/backend.log" 2>&1 &
BACKEND_PID=$!

python3 -m http.server "${DOWNLOAD_PORT}" \
  --bind 127.0.0.1 --directory "${TMP_DIR}/serve" \
  >"${TMP_DIR}/file-server.log" 2>&1 &
FILE_SERVER_PID=$!

wait_for_health

EMAIL="runtime-smoke-${SMOKE_ID}@example.com"
curl --max-time 10 -fsS -X POST "${BACKEND_URL}/api/v1/auth/register" \
  -H 'Content-Type: application/json' \
  --data "{\"account_type\":\"individual\",\"email\":\"${EMAIL}\",\"country\":\"IN\",\"password\":\"SmokePass123\",\"terms_accepted\":true,\"first_name\":\"Runtime\",\"last_name\":\"Smoke\"}" \
  >"${TMP_DIR}/register.json"
TOKEN=$(jq -er '.access_token' "${TMP_DIR}/register.json")

curl --max-time 10 -fsS "${BACKEND_URL}/api/v1/auth/me" \
  -H "Authorization: Bearer ${TOKEN}" >"${TMP_DIR}/me.json"
ACCOUNT_ID=$(jq -er '.account.id' "${TMP_DIR}/me.json")

(
  cd "${BACKEND_DIR}"
  env DATABASE_URL="${DATABASE_URL}" \
    .venv/bin/python scripts/seed_runtime_smoke.py --account-id "${ACCOUNT_ID}"
) >"${TMP_DIR}/seed.json"
TEMPLATE_ID=$(jq -er '.template_id' "${TMP_DIR}/seed.json")
TEMPLATE_VERSION_ID=$(jq -er '.template_version_id' "${TMP_DIR}/seed.json")
RUNTIME_ID=$(jq -er '.runtime_id' "${TMP_DIR}/seed.json")

jq -n \
  --arg template_id "${TEMPLATE_ID}" \
  --arg template_version_id "${TEMPLATE_VERSION_ID}" \
  --arg download_url "http://127.0.0.1:${DOWNLOAD_PORT}/report.json" \
  '{
    template_id: $template_id,
    template_version_id: $template_version_id,
    name: "Runtime Smoke Download",
    config: {
      workflowJson: {
        schemaVersion: "workflow.v1",
        workflowId: "runtime_smoke_download",
        version: "1.0.0",
        inputs: {},
        steps: [{
          id: "download_report",
          kind: "browser",
          substeps: [{
            id: "download_file",
            type: "browser.download_file",
            params: {
              url: $download_url,
              filename: "runtime-smoke-report.json",
              mime_type: "application/json",
              artifact_type: "report"
            }
          }]
        }],
        outputs: {report: "$actions.download_file.output"}
      }
    }
  }' >"${TMP_DIR}/install-request.json"

curl --max-time 10 -fsS -X POST "${BACKEND_URL}/api/v1/workflows" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H 'Content-Type: application/json' \
  --data-binary "@${TMP_DIR}/install-request.json" >"${TMP_DIR}/workflow.json"
WORKFLOW_ID=$(jq -er '.id' "${TMP_DIR}/workflow.json")

jq -n \
  --arg workflow_id "${WORKFLOW_ID}" \
  --arg idempotency_key "runtime-smoke-${SMOKE_ID}" \
  '{
    source: "web",
    idempotency_key: $idempotency_key,
    workflow_installation_id: $workflow_id,
    input_json: {}
  }' >"${TMP_DIR}/invoke-request.json"

curl --max-time 10 -fsS -X POST "${BACKEND_URL}/api/v1/workflow-invocations" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H 'Content-Type: application/json' \
  --data-binary "@${TMP_DIR}/invoke-request.json" >"${TMP_DIR}/invocation.json"
RUN_ID=$(jq -er '.run.id' "${TMP_DIR}/invocation.json")

(
  cd "${RUNTIME_DIR}"
  exec env \
    ACCOUNT_ID="${ACCOUNT_ID}" \
    RUNTIME_ID="${RUNTIME_ID}" \
    BACKEND_URL="${BACKEND_URL}" \
    RUNTIME_API_TOKEN="${RUNTIME_API_TOKEN}" \
    QUEUE_URL="${QUEUE_URL}" \
    QUEUE_KEY_PREFIX="${QUEUE_KEY_PREFIX}" \
    BROWSER_HEADLESS=true \
    BROWSER_EXECUTABLE_PATH="${BROWSER_EXECUTABLE_PATH}" \
    .venv/bin/python -c 'from replikate_runtime.worker import main; main()'
) >"${TMP_DIR}/runtime.log" 2>&1 &
RUNTIME_PID=$!

STATUS=""
for _ in $(seq 1 60); do
  curl --max-time 5 -fsS "${BACKEND_URL}/api/v1/runs/${RUN_ID}" \
    -H "Authorization: Bearer ${TOKEN}" >"${TMP_DIR}/run.json"
  STATUS=$(jq -er '.status' "${TMP_DIR}/run.json")
  if [[ "${STATUS}" == "completed" || "${STATUS}" == "failed" ]]; then
    break
  fi
  sleep 1
done

if [[ "${STATUS}" != "completed" ]]; then
  echo "Smoke run ended with status: ${STATUS:-unknown}" >&2
  echo "--- backend log ---" >&2
  tail -n 120 "${TMP_DIR}/backend.log" >&2 || true
  echo "--- runtime log ---" >&2
  tail -n 120 "${TMP_DIR}/runtime.log" >&2 || true
  exit 1
fi

curl --max-time 10 -fsS \
  "${BACKEND_URL}/api/v1/workflow-outputs?run_id=${RUN_ID}" \
  -H "Authorization: Bearer ${TOKEN}" >"${TMP_DIR}/outputs.json"
FILE_COUNT=$(jq -er 'length' "${TMP_DIR}/outputs.json")
if [[ "${FILE_COUNT}" -lt 1 ]]; then
  echo "Run completed without a registered workflow file" >&2
  exit 1
fi

ARTIFACT_PATH=$(jq -er '.[0].storage_path' "${TMP_DIR}/outputs.json")
require_file "${ARTIFACT_PATH}"

jq -n \
  --arg account_id "${ACCOUNT_ID}" \
  --arg workflow_id "${WORKFLOW_ID}" \
  --arg run_id "${RUN_ID}" \
  --arg runtime_id "${RUNTIME_ID}" \
  --arg status "${STATUS}" \
  --arg artifact_path "${ARTIFACT_PATH}" \
  --arg file_id "$(jq -er '.[0].id' "${TMP_DIR}/outputs.json")" \
  --arg checksum "$(jq -er '.[0].checksum_sha256' "${TMP_DIR}/outputs.json")" \
  '{
    status: $status,
    account_id: $account_id,
    workflow_id: $workflow_id,
    run_id: $run_id,
    runtime_id: $runtime_id,
    workflow_file_id: $file_id,
    artifact_path: $artifact_path,
    checksum_sha256: $checksum
  }'
