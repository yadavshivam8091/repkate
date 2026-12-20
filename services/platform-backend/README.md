# repkate-platform-backend

Backend API and platform orchestration service for Repkate.

## Purpose

This repo will contain the platform backend that owns durable product state and
coordinates workflow execution across runtime containers.

The first build target is Runtime Spine MVP:

- create workflow runs
- publish `RUN_REQUESTED`
- route runs through Runtime Master
- assign work to account runtime queues
- ingest runtime events
- reduce append-only events into current run state
- expose run and runtime debug APIs

## Ownership

Belongs here:

- public/internal backend APIs
- auth/user/account-facing backend logic
- workflow definitions, installations, runs, schedules
- Runtime Master worker
- event reducer worker
- scheduler worker later
- runtime provisioning coordinator later
- database migrations and backend models
- QueuePort interface and backend queue adapters

Does not belong here:

- web application UI
- gateway/reverse proxy config
- runtime-internal agent orchestration
- Browser Use Agent implementation
- portal pack implementation
- Docker Compose for shared infra, except service-local examples

## Related repos

| Repo | Responsibility |
|---|---|
| `repkate-web-platform` | User/admin web app |
| `repkate-gateway` | Edge gateway and routing |
| `repkate-deployment-artifacts` | Deployment, infra, architecture docs, environment artifacts |
| `repkate-runtime-control-plane` | Runtime-internal controller and agent orchestration |

## Current status

Bootstrap repository. Runtime Spine implementation is the next engineering step.

Planned stack:

- Python 3.12
- FastAPI
- SQLAlchemy + Alembic
- Postgres
- Valkey/Redis Streams through QueuePort
- pytest

## Versioning

Current version: `0.1.0`

This repo uses Semantic Versioning.

- Version source: `VERSION`
- Release notes: `CHANGELOG.md`
- Git tags: `vMAJOR.MINOR.PATCH`

Until `1.0.0`, API shapes, worker contracts, and database schemas may change
without backwards compatibility guarantees.
