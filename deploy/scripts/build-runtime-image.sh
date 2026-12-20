#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
DEPLOYMENT_DIR=$(cd "${SCRIPT_DIR}/.." && pwd)
WORKSPACE_DIR=$(cd "${DEPLOYMENT_DIR}/.." && pwd)
RUNTIME_DIR=${RUNTIME_CONTROL_PLANE_DIR:-"${WORKSPACE_DIR}/replikate-runtime-control-plane"}
RUNTIME_IMAGE=${RUNTIME_DOCKER_IMAGE:-replikate-runtime:v1}
RUNTIME_PLATFORM=${RUNTIME_DOCKER_PLATFORM:-linux/amd64}
RUNTIME_BASE_IMAGE=${RUNTIME_BASE_IMAGE:-python:3.12-slim-bookworm}

docker build \
  --platform "${RUNTIME_PLATFORM}" \
  --build-arg "RUNTIME_BASE_IMAGE=${RUNTIME_BASE_IMAGE}" \
  -t "${RUNTIME_IMAGE}" \
  "${RUNTIME_DIR}"
echo "Built runtime image: ${RUNTIME_IMAGE} (${RUNTIME_PLATFORM}, base=${RUNTIME_BASE_IMAGE})"
