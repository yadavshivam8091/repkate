#!/usr/bin/env node
// Build-time ONLY: introspect an installed @activepieces/piece-* package and
// dump its metadata (auth, actions, props, run source) as JSON for the Python
// generator. This is the ONLY stage that touches TypeScript/Node — the runtime
// never sees any of it (architecture decision 2026-07-15: no bridge, no child
// process; pieces are donors, not dependencies).
//
// Usage: node extract-piece.mjs @activepieces/piece-slack [--actions a,b,c] [--out out/]

import { mkdirSync, writeFileSync } from "node:fs";
import path from "node:path";

const args = process.argv.slice(2);
const pkg = args.find((a) => !a.startsWith("--"));
if (!pkg) {
  console.error("usage: node extract-piece.mjs <package> [--actions a,b] [--out dir]");
  process.exit(1);
}
const flag = (name, dflt) => {
  const i = args.indexOf(`--${name}`);
  return i !== -1 ? args[i + 1] : dflt;
};
const onlyActions = flag("actions", "")
  .split(",")
  .map((s) => s.trim())
  .filter(Boolean);
const outDir = flag("out", "out");

const mod = await import(pkg);

// The piece export is the value carrying `_actions`; the auth export usually
// ends with `Auth`. Both are found structurally so the script works for any piece.
const piece = Object.values(mod).find((v) => v && typeof v === "object" && v._actions);
if (!piece) {
  console.error(`no piece export with _actions found in ${pkg}`);
  process.exit(1);
}
const authExport =
  Object.entries(mod).find(([k, v]) => /auth$/i.test(k) && v && typeof v === "object")?.[1] ??
  piece.auth;

function jsonable(value) {
  try {
    return JSON.parse(JSON.stringify(value));
  } catch {
    return undefined;
  }
}

// Some pieces (Slack) embed scopes in the authUrl query (?scope=…&user_scope=…)
// instead of the scope field — recover them so least-privilege curation has the
// full list to trim from.
function scopesOf(a) {
  const declared = jsonable(a?.scope) ?? [];
  const fromUrl = [];
  try {
    const url = new URL(a?.authUrl ?? "");
    for (const key of ["scope", "user_scope"]) {
      const raw = url.searchParams.get(key);
      if (raw) fromUrl.push(...raw.split(/[,\s]+/).filter(Boolean).map((s) => `${key === "user_scope" ? "user:" : ""}${s}`));
    }
  } catch {
    /* authUrl absent or relative — nothing to recover */
  }
  return [...new Set([...declared, ...fromUrl])];
}

// Auth can be a single strategy or an array of alternative strategies
// (e.g. OAuth2 + service account). Normalize to a list of plain options.
function normalizeAuth(auth) {
  if (!auth) return [];
  const list = Array.isArray(auth) ? [...auth] : [auth];
  return list.map((a) => ({
    type: a?.type,
    displayName: a?.displayName,
    authUrl: a?.authUrl,
    tokenUrl: a?.tokenUrl,
    scope: scopesOf(a),
    required: a?.required,
    props: a?.props
      ? Object.fromEntries(
          Object.entries(a.props).map(([k, p]) => [
            k,
            { type: p?.type, displayName: p?.displayName, required: p?.required },
          ]),
        )
      : undefined,
  }));
}

function normalizeProp(p) {
  return {
    type: p?.type,
    displayName: p?.displayName,
    description: p?.description,
    required: p?.required,
    defaultValue: jsonable(p?.defaultValue),
    // static dropdowns carry literal options; dynamic ones carry a fetch fn
    options: jsonable(p?.options?.options)?.map?.((o) => ({ label: o.label, value: o.value })),
    dynamic: typeof p?.options === "function" || typeof p?.refreshers !== "undefined",
  };
}

// Deterministic endpoint hints: string literals in the (minified) run source
// that look like API paths/URLs. When exactly one clear endpoint remains, the
// generator can emit a real ConnectorHttpRequest; otherwise it stubs.
function endpointHints(src) {
  const hints = new Set();
  for (const m of src.matchAll(/["'`](\/api\/[A-Za-z0-9_.\-/]+)["'`]/g)) hints.add(m[1]);
  for (const m of src.matchAll(/["'`](https:\/\/[a-z0-9.\-]+\/[A-Za-z0-9_.\-/{}$]*)["'`]/g))
    hints.add(m[1]);
  // slack-style bare API method names ("chat.postMessage") passed to a client
  for (const m of src.matchAll(/["'`]([a-z]+\.[a-zA-Z]+(?:\.[a-zA-Z]+)?)["'`]/g)) {
    if (/^(chat|conversations|users|files|reactions|usergroups|views)\./.test(m[1]))
      hints.add(`/api/${m[1]}`);
  }
  return [...hints];
}

const actions = Object.entries(piece._actions)
  .filter(([name]) => onlyActions.length === 0 || onlyActions.includes(name))
  .map(([name, a]) => ({
    name,
    displayName: a.displayName,
    description: a.description,
    requireAuth: a.requireAuth,
    props: Object.fromEntries(
      Object.entries(a.props ?? {}).map(([k, p]) => [k, normalizeProp(p)]),
    ),
    runSource: String(a.run ?? ""),
    endpointHints: endpointHints(String(a.run ?? "")),
  }));

const result = {
  package: pkg,
  displayName: piece.displayName,
  description: piece.description,
  categories: jsonable(piece.categories),
  auth: normalizeAuth(authExport),
  actions,
  extractedAt: new Date().toISOString(),
};

mkdirSync(outDir, { recursive: true });
const outFile = path.join(outDir, pkg.split("/").pop() + ".json");
writeFileSync(outFile, JSON.stringify(result, null, 2));
console.log(
  `${outFile}: ${actions.length} action(s), auth strategies: ${result.auth
    .map((a) => a.type)
    .join(", ") || "none"}`,
);
