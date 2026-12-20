# repkate-agent-browser

Reusable browser product kernel for Repkate. This package owns browser-specific
contracts, deterministic execution boundaries, recipe authoring, training, and
selector healing.

The first runtime foundation includes provider-independent session ports, a local
Playwright/Chromium session provider, and a KasmVNC live-view adapter. Optional
dependency groups preserve the runtime/AI boundary:

- `runtime`: deterministic Playwright/Chromium execution.
- `stagehand`: optional Stagehand training and healing adapters.
- `browser-use`: optional browser-use training adapter.
- `models`: policy-approved model clients for selector healing.

The KasmVNC adapter controls host-provided system binaries; this Python package does
not install KasmVNC itself. The runtime worker must install only the base package plus `runtime`. LLM-capable
extras belong in a separate authoring/healing worker.

Authoritative design: `repkate-runtime-control-plane/docs/BROWSER_EXECUTION.md`.
