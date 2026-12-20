#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

load_env
require_cmd docker

compose up -d
compose ps

echo
echo "Local infra started."
echo "Postgres: localhost:${POSTGRES_PORT:-5432}"
echo "Valkey:   localhost:${VALKEY_PORT:-6379}"
echo "MinIO:    ${MINIO_ENDPOINT:-http://localhost:9000}"
echo "Console:  ${MINIO_CONSOLE_ENDPOINT:-http://localhost:9001}"
echo "Gateway:  http://localhost:${GATEWAY_PORT:-8080}"
echo "Temporal: localhost:${TEMPORAL_PORT:-7234} (UI http://localhost:${TEMPORAL_UI_PORT:-8233})"
echo "Engine:   http://localhost:${EXECUTION_ENGINE_PORT:-8083}/ready"
