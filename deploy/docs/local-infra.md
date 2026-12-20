# Local Infra

This repo owns Replikate local deployment dependencies.

## Services

| Service | Purpose | Compose file | Local endpoint |
|---|---|---|---|
| Caddy Gateway | Thin local edge routing | `compose.local.yaml` | `localhost:8080` |
| Postgres 16 | Durable source of truth | `compose.local.yaml` | `localhost:5432` |
| Valkey 8 | Redis Streams queue transport | `compose.local.yaml` | `localhost:6379` |
| MinIO | Local object storage | `compose.local.yaml` | `localhost:9000` |
| MinIO Console | Object storage UI | `compose.local.yaml` | `localhost:9001` |

## Setup

```bash
cp .env.example .env
scripts/dev-up.sh
```

## Status

```bash
scripts/dev-status.sh
```

## Stop

```bash
scripts/dev-down.sh
```

## Reset

This deletes local Docker volumes for Postgres, Valkey, and MinIO and removes
the gateway container.

```bash
scripts/dev-reset.sh
```

Type `RESET` when prompted.

## Compose files

```bash
docker compose -f compose.local.yaml up -d
```

The default scripts use `compose.local.yaml`.

Select another environment file with:

```bash
COMPOSE_FILE_NAME=compose.qa.yaml scripts/dev-status.sh
```

## Local resource limits

`compose.local.yaml` caps local containers so Docker Desktop cannot consume the
whole machine during normal development.

Default caps:

| Service | CPU | Memory | Notes |
|---|---:|---:|---|
| Postgres | `1.0` | `768m` | `128m` shared memory and `128m` tmpfs |
| Valkey | `0.5` | `384m` | internal `maxmemory=256mb`, `noeviction` |
| MinIO | `0.5` | `768m` | `128m` tmpfs |
| Gateway | `0.5` | `256m` | `64m` tmpfs |

Override limits in `.env` when local workload needs more room.

Named volumes remain persistent:

```text
replikate_postgres_data
replikate_valkey_data
replikate_minio_data
```

Docker named volumes do not provide a portable per-volume size limit in Compose.
For local safety, use container memory/process caps plus Docker Desktop disk
limits.
