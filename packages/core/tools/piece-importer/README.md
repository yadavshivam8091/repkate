# piece-importer

Build-time importer: Activepieces piece (MIT npm package) → repkate capability
scaffold in our house style. **Runs on a dev machine only — nothing here ever
ships in or runs inside the runtime** (architecture decision 2026-07-15: no
bridge, no child process; pieces are donors, not dependencies).

## Quick start (one command)

```
python3 pieces.py <name>                    # interactive: menu → pick → generate
python3 pieces.py notion --list             # just see what a piece offers
python3 pieces.py notion --actions createPage,find_page --yes    # CI mode
python3 pieces.py slack --all --yes         # everything
```

`pieces.py` auto-installs the npm package, extracts, shows every action with a
read/WRITE guess + required inputs + auto-wire/translate prognosis + the auth
strategy, generates into `generated/<provider>/`, and prints the remaining
manual steps. Base URLs for common providers are built in (`KNOWN_BASE_URLS`);
pass `--base-url` for anything else.

## Pipeline (what the one command runs)

```
1. npm install @activepieces/piece-<name>             (auto)
2. node extract-piece.mjs …                           → out/piece-<name>.json
   Deterministic: actions, props (types/required/descriptions/options),
   auth strategies (OAuth2 URLs + scopes), run() source, endpoint hints.
3. python3 generate_capability.py … [--actions a,b]   → generated/<name>/
   Deterministic: __init__ / manifest / connection / models / capabilities.
   Action bodies: auto-wired when exactly one endpoint hint was found,
   otherwise a fail-closed NotImplementedError stub embedding the source.
4. TRANSLATION PASS (LLM/human): implement stubbed bodies against the
   provider's REST API via ctx.connector_http; type the Out models
   (the 200→6 curation); fill not_for boundaries.
5. GOLDEN TEST: assert the exact requests the capability produces
   (see test_generated.py) — run from repkate-core/capabilities:
       uv run python ../tools/piece-importer/test_generated.py
6. Review + move generated/<name>/ into
   capabilities/repkate_capabilities/connectors/<name>/ and register.
```

## Rules

- The generated output is a SCAFFOLD — never merge without steps 4–6.
- Out models must be curated (never ship `raw` passthrough).
- `side_effecting` is heuristic at generation; verify per action.
- Synthetic side effects stay fail-closed (house gate is emitted by default).
- Pin piece versions in package.json; re-import deliberately, never auto.

## Proven 2026-07-15

- slack: `get_channel_history` auto-wired to `/api/conversations.history` —
  the same endpoint our hand-written `read_messages` uses.
- google_calendar: SDK-based piece → stubs → translated to Calendar REST v3;
  golden tests pass (request shape, +30min end default parity, URL-encoding,
  fail-closed gate, scanner metadata).
