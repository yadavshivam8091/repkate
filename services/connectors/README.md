# repkate-external-connectors-service

A small TypeScript service that executes connector actions behind one stable
Repkate API — both installed
[`@activepieces/piece-*`](https://github.com/activepieces/activepieces) actions
and our own hand-written connectors.

```text
POST /v1/execute
{
  "capability": "connector.slack.send_message",
  "capability_version": "1",
  "connection_id": "conn_123",
  "input": {"channel": "C123", "message": "Hello"}
}
```

The response is either `{status: "ok", output, attachments?}` or a classified
`{status: "error", kind, message, retry_after_sec?}` error.

## Flow

```text
execution engine
  -> POST /v1/execute
  -> resolve connection_id through the backend
  -> lazily fetch capability_ref + version from the backend
  -> adapt canonical credentials from the piece's declared auth type
  -> validate input
  -> map input to the installed Activepieces action
  -> execute action
  -> map and validate output
  -> return output
```

The backend catalog is the source of truth. The service caches each exact
capability version for `CAPABILITY_CACHE_TTL_MS` (five minutes by default) and
coalesces concurrent cache misses. It never downloads the full catalog.

## Two kinds of connector

| | Where it lives | Runner |
|---|---|---|
| **Borrowed** — ~750 providers | `@activepieces/piece-*` npm packages | `ActivepieceRunner` |
| **Custom** — what Activepieces lacks | `src/custom/<provider>/` | `RepkateRunner` |

A capability picks its path with one catalog field, `executor.runner`. Both
endpoints dispatch automatically: `/v1/execute` on that field, and
`/v1/connections/test` on the provider name. Callers never choose.

Nothing under `src/custom/` imports Activepieces — `src/custom/auth.ts` is our
own auth vocabulary, so dropping that dependency later is a deletion rather than
a rewrite.

**Adding a custom connector:
[`docs/CUSTOM_CONNECTORS.md`](docs/CUSTOM_CONNECTORS.md)** —
connector code, catalog JSON, icon, import and verification.

## Adding a capability (Activepieces)

1. Install the exact `@activepieces/piece-<provider>` package version.
2. Inspect and choose the provider action.
3. Write the reviewed capability JSON with its schemas and executor maps.
4. Import it with:

   ```bash
   npm run import-piece -- /absolute/path/to/capability.json
   ```

See [`src/connectors/README.md`](src/connectors/README.md) for the JSON shape.
There are no provider registry source files to maintain.

## Main files

```text
src/app.ts                       HTTP endpoint and error response
src/registry/registry.ts         lazy backend lookup, cache, piece/action loading
src/runner/pieceRunner.ts        schema validation, mapping, execution
src/credentials/credentialClient.ts
                                 generic connection-id redemption
src/scripts/importPiece.ts       reviewed capability importer
src/connectors/types.ts          capability definition types
src/runner/repkateRunner.ts      custom-connector execution (provider-agnostic)
src/custom/auth.ts               our own auth declarations + context builder
src/custom/registry.generated.ts GENERATED registry (prebuild/pretest)
src/custom/<provider>/           one folder per custom connector
src/connections/tester.ts        connection testing, both kinds
```

## Files

Piece file outputs are returned as base64 attachments. This service does not
hold object-storage credentials or upload files; the execution layer owns that.

## Current boundary

This service runs connector actions only. Polling remains an execution concern:
a polling capability is invoked through the same endpoint with cursor fields in
its normal input/output contract. Temporal/engine idempotency also remains above
this service; the connector wrapper stores no run, step, or attempt state.
