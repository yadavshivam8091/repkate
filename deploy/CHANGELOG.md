# Changelog

All notable changes to this repo will be documented here.

This repo uses Semantic Versioning.

## [0.5.0] - 2026-06-18

### Changed

- Replaced module-fragment compose layout with environment-specific compose files:
  `compose.local.yaml`, `compose.qa.yaml`, and `compose.prod.yaml`.
- Moved Caddy configs to root-level `caddy/`.
- Updated operational scripts to use one selected compose file through
  `COMPOSE_FILE_NAME` or `COMPOSE_FILE_PATH`.
- Added `scripts/migrate-platform-backend.sh bootstrap` to run backend
  migrations and then seed the idempotent internal super admin.

### Removed

- Removed top-level infra concern folders for `database`, `queue`, `storage`,
  `gateway`, and `migrations`.

## [0.4.0] - 2026-06-14

### Added

- Split local infra into top-level concern folders for database, queue, storage, gateway, and migrations.
- Switched compose execution to assemble module compose files behind one operational entrypoint.
- Added per-module documentation inside each module folder.

## [0.3.0] - 2026-06-14

### Added

- Restored `.env.example` as the local config source of truth.
- Integrated the runnable Caddy gateway into local deployment artifacts.
- Added gateway routing documentation and edge profile support.

## [0.2.0] - 2026-06-14

### Added

- Local Docker Compose baseline for Postgres, Valkey, and MinIO.
- Local `.env.example` configuration for infra, secrets provider placeholders, and backup settings.
- Development scripts for starting, stopping, checking, and resetting local infra.
- Migration orchestration scripts for backend-owned Alembic migrations.
- Manual Postgres and MinIO backup/restore scripts.
- Documentation for local infra, secrets, migrations, backups, and service ownership.

## [0.1.0] - 2026-06-14

### Added

- Initial repository ownership documentation.
- Initial version metadata.
