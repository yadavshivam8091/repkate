# replikate-deployment-artifacts

Deployment, infra, and architecture artifacts for Replikate.

## Purpose

This repo will contain shared non-application artifacts used to design, deploy,
and operate Replikate.

It is the home for:

- architecture documents
- system diagrams
- environment definitions
- environment-specific Docker Compose for shared infra
- Postgres/Valkey/object-storage development setup
- deployment runbooks
- operational notes

Despite the repo name, product-generated workflow artifacts such as downloaded
reports, screenshots, debug bundles, and extracted files do not belong here.
Those belong in object storage at runtime.

## Ownership

Belongs here:

- deployment manifests
- local, QA, and production compose files
- architecture docs and diagrams
- environment and runbook documentation
- generated diagram previews
- shared setup scripts

Does not belong here:

- web app code
- backend API implementation
- runtime controller code
- secrets or `.env` files with real credentials
- workflow output files

## Related repos

| Repo | Responsibility |
|---|---|
| `replikate-web-platform` | User/admin web app |
| `replikate-platform-backend` | Backend APIs and platform workers |
| `replikate-gateway` | Future dedicated edge repo if runtime is extracted |
| `replikate-runtime-control-plane` | Runtime-internal controller and agent orchestration |

## Current status

Local infra baseline is defined in `compose.local.yaml` for:

- Postgres 16
- Valkey 8
- MinIO
- Caddy edge gateway

## Compose Layout

Compose files are environment-specific and self-contained:

- `compose.local.yaml` starts Postgres, Valkey, MinIO, bucket setup, and Caddy.
- `compose.qa.yaml` is the QA stack template.
- `compose.prod.yaml` is the production gateway template for managed infra.

Caddy configs live under `caddy/`.

Current architecture docs and diagrams should still be migrated here as the
deployment/docs source of truth.

## Local infra

```bash
cp .env.example .env
scripts/dev-up.sh
scripts/dev-status.sh
scripts/dev-down.sh
```

Use a different compose file by setting `COMPOSE_FILE_NAME`:

```bash
COMPOSE_FILE_NAME=compose.qa.yaml scripts/dev-status.sh
```

This starts the shared local stack, including the thin Caddy gateway on
`http://localhost:8080`.

Reset local volumes:

```bash
scripts/dev-reset.sh
```

## Migrations

Database migration files are owned by `replikate-platform-backend`. This repo
only orchestrates migration execution.

```bash
scripts/migrate-platform-backend.sh current
scripts/migrate-platform-backend.sh upgrade
scripts/migrate-platform-backend.sh bootstrap
```

Deployment uses an expand/contract policy so old and new workflow/runtime
versions can run during upgrades.

## Initial Super Admin

After local infra is up, bootstrap migrations and one internal super-admin user
from `.env`:

```bash
scripts/migrate-platform-backend.sh bootstrap
```

The seed is idempotent by email. Existing users are promoted to `super_admin`;
password reset only happens when `SUPER_ADMIN_RESET_PASSWORD=true`.

## Backups

Manual local backups cover Postgres and MinIO:

```bash
scripts/backup-now.sh
```

Valkey is not backed up by default because it is queue transport, not durable
source of truth.

Production validation, metrics, alerting, secret providers, retention, and
restore drills are documented in `docs/production-operations.md`.

## Versioning

Current version: `0.5.0`

This repo uses Semantic Versioning.

- Version source: `VERSION`
- Release notes: `CHANGELOG.md`
- Git tags: `vMAJOR.MINOR.PATCH`

Until `1.0.0`, infra layout and deployment contracts may change without
backwards compatibility guarantees.
