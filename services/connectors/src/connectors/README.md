# Adding a connector capability

Capabilities are catalog records, not TypeScript registry files. The connector
service fetches the requested `capability_ref` and `version` from the backend on
first use, caches it, and invokes the configured Activepieces action.

## Steps

Generate the installed Activepieces action catalog when package versions change:

```bash
npm run generate-catalog
```

This writes one `catalog-json/connector.<provider>.<action>.json` file per
executable action. Input schemas and maps come from Activepieces property
metadata. When an action does not publish output metadata, its raw response is
preserved as `output.result` instead of guessing output fields.

1. Install the provider piece at a reviewed version:

   ```bash
   npm install @activepieces/piece-<provider>@<version>
   ```

2. Inspect the piece's exported provider and action names.

3. Sync the capability's authoring and connection metadata into the backend
   catalog, then create the reviewed execution JSON using the canonical fields:

   ```json
   {
     "capability_ref": "connector.slack.send_message",
     "version": "1",
     "provider": "slack",
     "action": "send_message",
     "connection": "credential",
     "input_schema": {
       "type": "object",
       "properties": {
         "channel": { "type": "string", "minLength": 1 },
         "message": { "type": "string", "minLength": 1 }
       },
       "required": ["channel", "message"]
     },
     "output_schema": {
       "type": "object",
       "properties": {
         "ts": { "type": "string" },
         "channel": { "type": "string" }
       },
       "required": ["ts", "channel"]
     },
     "executor": {
       "runner": "ActivepieceRunner",
       "provider": "slack",
       "action": "send_channel_message",
       "input_map": { "channel": "channel", "message": "text" },
       "output_map": { "ts": "ts", "channel": "channel" }
     },
     "enabled": true
   }
   ```

4. Import that exact document:

   ```bash
   npm run import-piece -- /absolute/path/to/capability.json
   ```

5. Run one real provider call to verify the input and output maps.

The importer verifies that the installed Activepieces package exposes the named
action. Generated files are baselines and must be reviewed before importing them
into the backend catalog. A new contract version gets a new numeric `version`;
changing only the underlying implementation keeps the same capability identity
and updates its `executor` mapping.
