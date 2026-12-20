# repkate-capabilities

Shared capability implementations installed by the backend and runtime. Provider
connection declarations contain data only. The runtime connector credential layer
owns secret resolution and authentication; the HTTP layer owns only network and
response policy. The engine owns retries and durable execution.

## Provider layout

Each external provider is a small package:

```text
connectors/<provider>/
  manifest.py       provider identity, connection, protocols, and origin policy
  connection.py     declarative connection fields and validation request
  models.py         typed capability input and output contracts
  capabilities.py   thin provider operations using RunContext ports
  __init__.py        public capability exports
```

`functions.py` is retained only where an existing import path needs a transitional
re-export. New providers use `capabilities.py`.

Shared helpers in `connectors/_http.py` only handle the common runtime port
guard and object-response check. Every provider still owns its connection
declaration, endpoint paths, request shape, typed models, and response parsing.

The scanner starts from `manifest.py` and imports only the modules listed in
`ProviderManifest.capability_modules`. It rejects duplicate capability names and
capabilities whose protocol is not declared by the provider.

## SDK policy

1. Official provider API documentation is the source of truth.
2. Use `ConnectorHttpPort` by default for ordinary REST APIs. It centralizes
   host allowlists, timeouts, response-size limits, and error classification.
3. Use an official Python SDK only when it removes substantial protocol work such
   as request signing, multipart resumable upload, webhook verification, or a
   complex typed protocol. Keep it behind the same provider capability boundary.
4. Do not make Nango, Activepieces, Flowise, or another integration framework a
   runtime dependency. Their implementations are useful behavioral references,
   but their TypeScript framework contracts and credential models are not ours.
5. Never put credentials in workflow JSON, capability inputs, outputs, events, or
   logs. The runtime resolves them at the point of use.

## Retry policy

- Provider connection metadata, credential leases, and provider calls classify
  transport failures plus HTTP 408, 429, and 5xx as transient.
- One operation-level retry ladder applies bounded exponential backoff with jitter.
  Do not add nested provider retries because attempt counts multiply quickly.
- Read-only requests are safe to retry. A side-effecting request that loses its
  response or receives HTTP 408/5xx is `verify_then_retry`, never a blind retry.
- Side-effecting capabilities should provide a verifier or a provider-supported
  idempotency key. Without either, uncertain completion becomes a human gate.

## Implemented native providers

- Slack: send a message and read channel history.
- WhatsApp Cloud API: send text and template messages.
- Razorpay: create and fetch payment links.

The second native HTTP batch adds Google Workspace (Drive, Sheets, Calendar,
Contacts, Docs), Microsoft 365 (Outlook, Teams, Excel), Zoho (Books, CRM,
Inventory, Recruit), Cashfree, HubSpot, and Notion.

Shiprocket needs a generic token-exchange connection strategy. Shopify and
WooCommerce need an account-approved dynamic-origin policy. Amazon SP-API needs
AWS request signing, and Tally needs a private-network/local bridge. Those are
deliberately separate framework additions rather than unsafe partial connectors.
