# Service Map

This repo provides shared local services. Application ownership remains in the
service repos.

## Local dependencies

| Dependency | Local provider | Owner of business state |
|---|---|---|
| Gateway | `replikate-deployment-artifacts` Compose | Edge transport only, no business state |
| Postgres | `replikate-deployment-artifacts` Compose | `replikate-platform-backend` |
| Valkey | `replikate-deployment-artifacts` Compose | QueuePort producers/consumers |
| MinIO | `replikate-deployment-artifacts` Compose | Storage/Profile services |

## Repo boundaries

| Repo | Owns |
|---|---|
| `replikate-web-platform` | User/admin frontend |
| `replikate-platform-backend` | APIs, Runtime Master, scheduler, reducer, DB schema |
| `replikate-gateway` | Future dedicated edge repo if extracted from infra |
| `replikate-runtime-control-plane` | Runtime job claim, heartbeat, LangGraph/agent orchestration |
| `replikate-deployment-artifacts` | Infra, deployment scripts, docs, runbooks |

## Runtime source of truth

- Postgres is durable truth.
- MinIO stores durable files and encrypted bundles.
- Valkey transports jobs/events and should be recoverable from durable state.
