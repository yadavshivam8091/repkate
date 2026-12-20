# Custom connectors (RepkateRunner)

Providers Activepieces has no piece for. Nothing here imports Activepieces —
`auth.ts` is our own vocabulary, modelled on their `PieceAuth`, so dropping that
dependency later is a deletion rather than a rewrite.

```
auth.ts      RepkateAuth declarations + buildAuthContext   (shared)
types.ts     RepkateConnector / ConnectorAction / results  (shared)
index.ts     re-exports the generated registry             (shared)
registry.generated.ts   GENERATED from the folders below — do not edit
bharatpe/ delhivery/ flipkart/ meesho/ paytm/ phonepe/ shiprocket/ tally/
             each: auth.ts · client.ts · index.ts
```

Each folder default-exports a `RepkateConnector`:

```ts
export const myntra: RepkateConnector = {
  provider: 'myntra',                    // === executor.provider, === folder name
  auth: myntraAuth,                      // RepkateAuth.secretText / oauth2 / …
  validate: async ({ auth }) => { /* … */ },   // optional connection test
  actions: { get_order: async (auth, input) => /* … */ },
};

export default myntra;
```

There is no list to update: `registry.generated.ts` is regenerated from the
folders on every `npm run build` / `npm test` / `npm run dev`. A folder whose
`index.ts` lacks a default export fails the generator by name.

Both endpoints route here automatically: `/v1/execute` when the catalog says
`executor.runner: "RepkateRunner"`, and `/v1/connections/test` when the provider
name is in `CONNECTORS`.

**Full guide: [docs/CUSTOM_CONNECTORS.md](../../docs/CUSTOM_CONNECTORS.md)** —
connector code, catalog JSON, icon, import and verification.
