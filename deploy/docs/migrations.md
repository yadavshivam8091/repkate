# Migrations

Database schemas are owned by `replikate-platform-backend`.

This repo only orchestrates migration commands during deployment.

## Migration owner

| Responsibility | Repo |
|---|---|
| Alembic migration files | `replikate-platform-backend` |
| DB models | `replikate-platform-backend` |
| Migration execution scripts | `replikate-deployment-artifacts` |
| Local Postgres service | `replikate-deployment-artifacts` |

## Policy

Use expand/contract migrations.

Normal deploy migrations must be additive:

- add tables
- add nullable columns
- add columns with safe defaults
- add indexes
- add dual-read or dual-write support when needed

Normal deploy migrations must not:

- drop tables
- drop columns
- rename columns directly
- rewrite data in a way that breaks old running workflow/runtime versions

Destructive cleanup runs only after old workflow and runtime versions are drained.

## Compatibility gate

`scripts/check-platform-backend-schema.sh` expects backend-owned compatibility
metadata at:

```text
../replikate-platform-backend/schema/compatibility.json
```

Expected minimum shape:

```json
{
  "policy": "expand-contract",
  "compatibleWithOldRuntime": true,
  "allowsDestructiveMigrations": false
}
```

If this file is missing or unsafe, deployment migration is blocked.

## Commands

```bash
scripts/migrate-platform-backend.sh current
scripts/migrate-platform-backend.sh upgrade
scripts/migrate-platform-backend.sh bootstrap
scripts/migrate-platform-backend.sh downgrade-one
```

`bootstrap` runs `upgrade head` and then calls the backend-owned idempotent
super-admin seed script. Set these values in `.env` first:

```bash
SUPER_ADMIN_EMAIL=admin@example.com
SUPER_ADMIN_PASSWORD='ChangeMe123'
```

The backend repo location can be overridden:

```bash
PLATFORM_BACKEND_DIR=/path/to/replikate-platform-backend scripts/migrate-platform-backend.sh current
```

Until `replikate-platform-backend` has Alembic configured, these scripts fail
with an explicit message.

When `uv` is available, migration scripts use a repo-local ignored cache at:

```text
.cache/uv
```
