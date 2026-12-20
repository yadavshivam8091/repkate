# repkate-custom-connectors

Our own connectors, written as pieces on ActivePieces' MIT `pieces-framework` — the
same shape (`createAction`, typed props, declared auth) as the upstream catalog, so
they're loaded and executed by `repkate-connector-service` through the same runner.

Use this repo for anything the upstream ActivePieces catalog doesn't cover:

```
India-specific depth   GST portal steps, Tally, India ATS integrations
bespoke providers       anything internal or too niche for the public catalog
```

One piece per provider under `src/pieces/`. Each capability still needs an output
schema authored here if the action doesn't declare one — required for the facts
sheet / `case_effects` / `{{$.}}` validation downstream.

Not for: voice / meet-bot / avatar interview / browser-portal sessions — those are
the **session tier**, not connectors. See
`docs/architecture/16-workflow-execution-new-design-v1.md` §5 in
`repkate-platform-backend`.

## Status

Scaffold only.
