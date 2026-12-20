# RepKate Web Platform

User-facing web application for RepKate.

## Purpose

This repo will contain the web platform used by customers and operators to set up,
manage, and debug RepKate workflows.

The web platform is the primary human-facing surface for:

- account onboarding
- workflow installation and configuration
- guided portal login
- schedule and trigger management
- run status and timeline views
- artifact/result review
- admin and support debugging screens

## Ownership

This repo owns frontend application code only.

Belongs here:

- web UI routes and pages
- frontend components
- frontend API clients
- browser-side state management
- user/admin dashboards
- frontend tests

Does not belong here:

- backend API implementation
- Runtime Master or queue workers
- account runtime container logic
- Docker/infra definitions, except frontend-specific dev helpers
- downloaded workflow artifacts

## Related repos

| Repo | Responsibility |
|---|---|
| `repkate-platform-backend` | Backend APIs, platform workers, run state, Runtime Master, reducer |
| `repkate-gateway` | Edge gateway and routing |
| `repkate-deployment-artifacts` | Deployment, infra, architecture docs, environment artifacts |
| `repkate-runtime-control-plane` | Runtime-internal controller and agent orchestration |

## Current status

Bootstrap repository. Frontend stack and implementation are not started yet.

Initial expected stack: Next.js/React, TypeScript, Tailwind or equivalent design
system after the product UI direction is locked.

## Versioning

Current version: `0.1.0`

This repo uses Semantic Versioning.

- Version source: `VERSION`
- Release notes: `CHANGELOG.md`
- Git tags: `vMAJOR.MINOR.PATCH`

Until `1.0.0`, UI routes, component contracts, and API client shapes may change
without backwards compatibility guarantees.
