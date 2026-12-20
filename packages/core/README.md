# packages/core

Shared Python packages (a [uv](https://docs.astral.sh/uv/) workspace, `mypy --strict`) that the backend uses at compose time and the runtime uses at run time. Both sides pin the same version, so validation can never drift between them.

| Package | What it owns |
|---|---|
| [`contracts/`](contracts/) | The workflow contract: the `map.v1` grammar (`$ref` / `$template` / `$coalesce`, `when` trees), the ref-path resolver, a JSON-Schema assignability checker, and the shared edge validator. |
| [`capabilities/`](capabilities/) | Provider capability implementations. Each provider declares its connection, typed I/O models and thin operations over `RunContext` ports. |
| [`agent-browser/`](agent-browser/) | The browser automation kernel: Playwright/Chromium sessions, recipe authoring, selector healing, and optional Stagehand / browser-use adapters. |
| [`tools/piece-importer/`](tools/piece-importer/) | Generates capability definitions from Activepieces pieces. |

```bash
uv sync && uv run pytest && uv run mypy
```
