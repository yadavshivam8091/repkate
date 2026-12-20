# Billing Service V1

Billing is deterministic platform code. Postgres ledger rows are durable usage
facts; no agent, queue depth, retry count, or in-flight runtime state determines
charges.

## Meter semantics

| Meter | Unit | V1 fact |
|---|---|---|
| `workflow_runs` | `runs` | One terminal completed or failed workflow run. |
| `runtime_duration` | `seconds` | Explicit runtime seconds attributed by the terminal run event. |
| `browser_duration` | `seconds` | Explicit browser-active seconds attributed by the terminal run event. |
| `agent_actions` | `actions` | Durable agent actions attempted during the run. |
| `storage_bytes` | `bytes` | New durable output bytes written by the run, not a storage snapshot. |
| `notification_deliveries` | `deliveries` | Durable delivery outcomes attributed by the terminal run event. |

Each source event may create at most one ledger row per meter and account.
Retries return the existing row; a replay with different fact data is a
conflict. Period calculations use UTC-aware half-open intervals
`[period_start, period_end)`.

## Entitlements and pricing

`billing_subscription` stores provider-neutral plan status, period boundaries,
and feature keys. `billing_usage_limit` stores optional enforceable allowances
per meter. A configured active/trialing subscription with no limit for a meter
means that meter is unlimited; no active subscription is denied by limit
checks.

The usage ledger contains no currency, price, rate, invoice, or payment-provider
data. A later rating layer can apply versioned prices to immutable quantities
without rewriting usage history.
