#!/usr/bin/env bash

set -euo pipefail

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/lib/common.sh"

load_env
require_cmd docker

confirm_or_exit "RESET" "This deletes local Replikate Docker containers and volumes for Postgres, Valkey, and MinIO, and removes the local gateway container."

compose --profile tools down --volumes --remove-orphans

echo "Local infra volumes deleted."
