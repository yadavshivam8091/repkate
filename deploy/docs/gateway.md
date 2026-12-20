# Gateway

## Purpose

`replikate-deployment-artifacts` currently owns the runnable local edge gateway.
This keeps bootstrap, shared infra, and edge routing in one operational path
until gateway concerns need an independent release cycle.

## Runtime location

The local gateway source of truth lives at:

- `caddy/Caddyfile.local`
- `compose.local.yaml`
- `.env.example` gateway variables

## Routes

| Path | Upstream | Notes |
|---|---|---|
| `/` | `replikate-web-platform` | Main web UI |
| `/api/*` | `replikate-platform-backend` | Standard API traffic |
| `/api/ai/*` | `replikate-platform-backend` | Token streaming and long responses |
| `/api/voice/*` | `replikate-platform-backend` | Long-lived voice/control paths |
| `/health` | gateway | Liveness endpoint |

## Streaming policy

`/api/ai/*` and `/api/voice/*` are explicitly separated from generic API
routing so the edge can keep low-latency flush behavior:

- `flush_interval -1`
- `stream_timeout 24h`
- `stream_close_delay 5m`

## Extraction rule

This runtime can move back into `replikate-gateway` when one of these becomes
true:

- gateway releases are independent from shared infra releases
- edge policy grows materially beyond thin routing
- deployment targets need dedicated gateway packaging
- Kubernetes ingress or multi-environment edge logic becomes primary
