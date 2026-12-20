# repkate-contracts

Shared workflow contract machinery for Repkate — the "Python JAR" both the
platform backend (compose-time) and the runtime control plane (run-time) pin at
the SAME tag, so validation and resolution can never drift between them.

Authoritative design: `repkate-runtime-control-plane/docs/MAPPING_AND_CONTROL_FLOW.md`
(map.v1 rev 2, decisions D1–D11).

## What lives here (and what doesn't)

| In this repo | NOT in this repo |
|---|---|
| map.v1 grammar model (`$ref` / `$template` / `$coalesce`, `when` trees) | capability implementations (runtime image) |
| ref path parser, resolver (fail-loud, whole-value, redaction) | capability declarations (travel as `capabilities.json` data) |
| conservative JSON-Schema assignability checker | executors, walker, DBOS wiring |
| the shared edge validator (composer loop / deploy-check / runtime) | backend API, composer LLM |
| catalog + sync envelope models, version constants | credentials, connections |

## Layout

```
repkate_contracts/
├── versions.py        MAP_VERSION · SYNC_SCHEMA · WORKFLOW/RUN_PLAN schema ids
├── artifact.py        the ONE durable Artifact descriptor (D3)
├── catalog.py         CatalogEntry · Safety · SyncEnvelope · compute_digest
└── mapping/
    ├── paths.py       ref path grammar (roots inputs|steps; item/loop/env/run reserved)
    ├── model.py       Ref/Template/Coalesce + When tree + guard implication
    ├── resolver.py    resolve_params/resolve_when/redacted — MissingRefError fail-loud
    ├── assignability.py  conservative schema-compat (unprovable = reject)
    └── validator.py   validate_ops → list[MappingError] (the composer-loop backstop)
```

## Gates

```
uv sync --extra dev
uv run ruff check . && uv run mypy && uv run pytest -q
```
