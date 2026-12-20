# Custom connectors

How to add a provider Activepieces has no piece for — Indian marketplaces,
logistics, GST portals, anything bespoke.

Already in the repo, copy any of them: **flipkart** (OAuth2), **tally** (local
XML, no auth), and API-key connectors **meesho**, **shiprocket**, **delhivery**,
**paytm**, **phonepe**, **bharatpe**.

---

## TL;DR

Three files in one new folder, then import the catalog. Nothing else — the
registry, the runner and both API endpoints pick it up on their own.

```
src/custom/myntra/
├── auth.ts      how it authenticates
├── client.ts    base URL + error handling
└── index.ts     the connector: auth + validate + actions   ← default-export it
```

```bash
npm test                       # regenerates the registry, runs the suite
```

---

## How it fits together

| | Borrowed | Custom |
|---|---|---|
| Providers | ~750 Activepieces pieces | whatever we write |
| Lives in | `@activepieces/piece-*` (npm) | `src/custom/<provider>/` |
| Runner | `ActivepieceRunner` | `RepkateRunner` |

One catalog field decides which runs:

```json
"executor": { "runner": "RepkateRunner", "provider": "myntra", "action": "get_order" }
```

Both endpoints dispatch on their own — `/v1/execute` on `executor.runner`,
`/v1/connections/test` on the provider name. Callers never choose, and the
backend, engine and UI cannot tell the two apart.

**Nothing under `src/custom/` imports Activepieces.** `auth.ts` is our own
vocabulary, so dropping that dependency later is a deletion, not a rewrite.

---

## Worked example — a complete connector

Copy these three files verbatim, change the names, and you have a connector.

### `src/custom/myntra/auth.ts`

```ts
import { RepkateAuth } from '../auth.js';

/** Myntra Partner API — a single API key sent as a bearer token. */
export const myntraAuth = RepkateAuth.secretText({
  name: 'api_key',          // MUST match the catalog's connection_spec field name
  displayName: 'API Key',
  secret: true,
});
```

### `src/custom/myntra/client.ts`

```ts
import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const BASE_URL = 'https://partner.myntra.com/v1';

export async function myntraFetch(
  method: string,
  path: string,
  auth: AuthContext,
  body?: unknown,
  query?: Record<string, string | undefined>,
): Promise<unknown> {
  const headers = await auth.getHeaders();
  headers['Content-Type'] = 'application/json';

  const url = new URL(BASE_URL + path);
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value) url.searchParams.set(key, value);
  }

  const options: RequestInit = { method, headers };
  if (body && method !== 'GET') options.body = JSON.stringify(body);

  const response = await fetch(url.toString(), options);
  const text = await response.text();

  if (response.ok) return JSON.parse(text);

  let parsed: { message?: string; error?: string } = {};
  try {
    parsed = JSON.parse(text);
  } catch {
    /* provider returned non-JSON; fall back to the raw body */
  }
  const detail = parsed.message ?? parsed.error ?? text.slice(0, 200);

  // 4xx is the caller's fault — retrying the identical request cannot fix it.
  // Throw a typed ConnectorError so `kind` survives; a plain Error carries the
  // status only in its text, and the engine would retry a 401 forever.
  throw new ConnectorError(
    response.status >= 400 && response.status < 500 && response.status !== 429
      ? 'permanent'
      : 'transient',
    `Myntra API ${response.status}: ${detail}`,
  );
}
```

### `src/custom/myntra/index.ts`

```ts
import type { RepkateConnector } from '../types.js';
import { myntraAuth } from './auth.js';
import { myntraFetch } from './client.js';

export const myntra: RepkateConnector = {
  provider: 'myntra',            // === executor.provider AND the folder name
  auth: myntraAuth,

  /** Cheapest authenticated call. Reuse a path an action already calls so the
   *  probe cannot rot into rejecting good credentials. */
  validate: async ({ auth }) => {
    await myntraFetch('GET', '/orders', auth, undefined, { limit: '1' });
    return { valid: true };
  },

  actions: {
    // key === executor.action in the catalog
    get_order: async (auth, input) =>
      myntraFetch('GET', `/orders/${String(input.order_id ?? '')}`, auth),

    list_orders: async (auth, input) =>
      myntraFetch('GET', '/orders', auth, undefined, input as Record<string, string>),

    cancel_order: async (auth, input) =>
      myntraFetch('POST', `/orders/${String(input.order_id ?? '')}/cancel`, auth, input),
  },
};

export default myntra;   // ← required: the generator finds connectors by this
```

That is the whole connector. **There is no registry to edit.**

---

## Reference

### Auth declarations

| Declaration | Credential it expects | `getHeaders()` gives |
|---|---|---|
| `RepkateAuth.none()` | — | `{}` |
| `RepkateAuth.secretText({ name, displayName, secret })` | that one field | `Authorization: Bearer <value>` |
| `RepkateAuth.basicAuth(userField?, passField?)` | username + password | `Authorization: Basic <base64>` |
| `RepkateAuth.customAuth([ …fields ])` | several fields | `{}` — read `auth.credentials` yourself |
| `RepkateAuth.oauth2({ authUrl, tokenUrl, scopes?, refresh? })` | `access_token` (+ `refresh_token`) | `Authorization: Bearer <token>` |

`oauth2` refreshes an expired token automatically and coalesces concurrent
refreshes. It refuses to refresh when `refresh: false` or no `refresh_token` is
present, and it will **not** guess a token endpoint — that would POST your
refresh token to someone else's host.

Field `name`s must match `connection_specs[].fields[].name` in the catalog. That
is the contract between the connect form and your action.

### Input and output

`input` arrives **already mapped** through `executor.input_map`, so read the
map's *values* (provider-side names), not your schema's field names:

```json
"input_map": { "order_id": "orderId" }    →  input.orderId
"input_map": { "order_id": "order_id" }   →  input.order_id
```

The return value is mapped out through `output_map`, where `"$"` is the whole
response. **Both are schema-validated** against the capability's
`input_schema` / `output_schema`, so a mismatch fails loudly rather than
producing a half-empty object.

### Errors

Throw `ConnectorError('permanent' | 'transient' | 'rate_limited', message)`.

Permanent stops the run; transient is retried. A plain `Error` carries the
status only inside its text, so it always classifies as **transient** — which
means a 401 retries forever. Always type 4xx as permanent.

### `validate` is optional

Omit it and the credential is stored *unverified*: the API returns
`{ valid: true, tested: false }` and the UI says so honestly. It never claims a
credential works when nothing checked it. Make the probe check
`response.ok` — a probe that ignores the status code passes against a dead
provider.

---

## Catalog entries

One JSON file per action. The connector is invisible until these are imported —
this is what the composer offers and what the connect form renders.

`catalog-json/connector.myntra.get_order.json`:

```json
{
  "provider": "myntra",
  "display_name": "Myntra Partner",
  "provider_description": "Manage Myntra marketplace orders and returns.",
  "icon_url": "/icons/myntra.png",
  "connection": "credential",
  "connection_specs": [
    {
      "kind": "api_key",
      "fields": [
        { "name": "api_key", "label": "API Key", "secret": true, "required": true }
      ]
    }
  ],
  "show_on_ui": true,
  "featured": "f1",
  "display_category": "E-Commerce",
  "long_description": "Longer copy for the connector detail view.",

  "capability_ref": "connector.myntra.get_order",
  "version": "1",
  "action": "get_order",
  "type": "action",
  "category": "connector",
  "description": "Get an order by ID.",
  "tags": ["commerce", "myntra"],
  "input_schema": {
    "type": "object",
    "properties": { "order_id": { "type": "string", "minLength": 1 } },
    "required": ["order_id"]
  },
  "output_schema": {
    "type": "object",
    "properties": { "result": {} },
    "required": ["result"]
  },
  "safety": {
    "effect": "read",
    "risk": "low",
    "requires_approval": false,
    "supports_idempotency": false
  },
  "executor": {
    "runner": "RepkateRunner",
    "provider": "myntra",
    "action": "get_order",
    "input_map": { "order_id": "order_id" },
    "output_map": { "result": "$" }
  },
  "is_default": true,
  "enabled": true
}
```

### Four things that must agree

| Catalog | Code |
|---|---|
| `executor.provider` | `provider` in `index.ts` **and** the folder name |
| `executor.action` | a key in `actions` |
| `connection_specs[].fields[].name` | the `name` in your auth declaration |
| `capability_ref` | must equal `connector.{provider}.{action}` — enforced |

The first ten fields are **provider-level** and must be identical in every file
for that provider; the importer upserts one provider row from them. Everything
from `capability_ref` down is per action.

### `connection` values

`credential` (api_key / basic / custom) · `oauth` · `none` · `guided_login` ·
`platform`.

`none` means no credential and no Connect button. It also **overrides** the
connector's auth declaration for that capability, so a public endpoint on an
authenticated provider is not forced through its auth.

### Curation

`show_on_ui: false` (the default) keeps a connector out of the picker while you
build it. `featured` is `f1` | `f2` | `f3`; the picker orders connected first,
then f1 → f2 → f3. India-first providers belong in `f1`.

---

## Icon

```
repkate-platform-backend/icons/<provider>.png            served by the API
repkate-web-platform/public/connectors/<provider>.png    bundled, avoids a fetch
```

```bash
cd repkate-web-platform && node scripts/generate-connector-icon-manifest.mjs
```

The UI tries the bundled copy first and falls back to the API, so backend-only
works — it just costs a request. Set `icon_url` to `/icons/<provider>.png`.

---

## Import and run

```bash
# 1 — import the catalog entries
cd repkate-platform-backend
uv run python scripts/sync_capabilities.py \
  --input "../repkate-github/repkate-external-connectors-service/catalog-json/connector.myntra.*.json"

# 2 — rebuild and restart the service
cd ../repkate-deployment-artifacts
docker compose -f compose.local.yaml up -d --build connector-service
```

The importer upserts, so re-running is safe and preserves `capability_ref`
identity.

---

## Verify

```bash
TOKEN=local-connector-token-change-me

# your validate runs — a junk credential must give a VERDICT
curl -s -X POST http://localhost:8081/v1/connections/test \
  -H 'content-type: application/json' -H "authorization: Bearer $TOKEN" \
  -d '{"provider":"myntra","credentials":{"api_key":"dummy"}}'
# → {"valid":false,"tested":true,"error":"Myntra API 401: …"}

# dispatch reaches RepkateRunner — no credential gives a PERMANENT error
curl -s -X POST http://localhost:8081/v1/execute \
  -H 'content-type: application/json' -H "authorization: Bearer $TOKEN" \
  -d '{"capability":"connector.myntra.get_order","capability_version":"1",
       "connection_id":null,"input":{"order_id":"X"}}'
# → {"status":"error","kind":"permanent","message":"… requires a 'credential' connection …"}

# the connect form renders
curl -s "http://localhost:8000/api/v1/accounts/$ACCOUNT_ID/connections/myntra/config"
```

Then connect it in the UI and run a workflow step.

---

## Troubleshooting

| Symptom | Cause |
|---|---|
| `piece '@activepieces/piece-x' could not be loaded` on **test** | Provider name doesn't match the folder / `provider` field, so it fell through to the Activepieces loader |
| `no custom connector for 'x'` on **execute** | Same mismatch, or the registry wasn't regenerated (`npm run generate-registry`) |
| `no handler for action 'y'` | `executor.action` in the catalog has no matching key in `actions` |
| `must default-export its connector` | Missing `export default` at the bottom of `index.ts` |
| Action gets `undefined` inputs | Reading your schema's names instead of the `input_map` values |
| `invalid output for capability …` | `output_map` and `output_schema` disagree |
| Everything retries forever | Throwing plain `Error` instead of `ConnectorError('permanent', …)` |
| Connection saves but shows unverified | No `validate` declared — expected, and reported honestly |

---

## Checklist

- [ ] `src/custom/<provider>/{auth,client,index}.ts`, with `export default`
- [ ] `provider` === folder name === `executor.provider`
- [ ] Action keys === `executor.action`; auth field names === `connection_specs`
- [ ] 4xx thrown as `ConnectorError('permanent', …)`
- [ ] `validate` added (or a deliberate decision to leave it unverified)
- [ ] One catalog JSON per action; provider-level fields identical across them
- [ ] Icon in backend `icons/`, ideally FE `public/connectors/` + manifest
- [ ] Imported with `sync_capabilities.py`, service rebuilt
- [ ] `/v1/connections/test` returns a verdict; `/v1/execute` routes to RepkateRunner
- [ ] `show_on_ui` + `featured` set when it is ready to be seen
