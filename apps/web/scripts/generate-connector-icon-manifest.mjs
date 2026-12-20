/**
 * Regenerate lib/connector-icon-manifest.ts from public/connectors/.
 *
 *   node scripts/generate-connector-icon-manifest.mjs
 *
 * The manifest exists so the UI can resolve a bundled icon path synchronously —
 * no request, and no 404 for slugs we don't ship. Run this after adding or
 * removing anything in public/connectors.
 */

import { readdirSync, writeFileSync } from "node:fs"
import { extname, basename, join } from "node:path"

const DIR = "public/connectors"
const ALLOWED = new Set([".png", ".svg", ".jpg", ".jpeg"])

const entries = {}
for (const file of readdirSync(DIR).sort()) {
  const extension = extname(file).toLowerCase()
  if (ALLOWED.has(extension)) {
    entries[basename(file, extname(file))] = extension
  }
}

const body = `/**
 * Which connector slugs ship a bundled icon under \`public/connectors/\`, and
 * with what extension (the set is mixed: png/svg/jpg).
 *
 * GENERATED — do not hand-edit. Regenerate after changing public/connectors:
 *   node scripts/generate-connector-icon-manifest.mjs
 *
 * A manifest rather than probing: it lets the UI resolve an icon path
 * synchronously, with no request and no 404 for the ones we don't bundle.
 */

const ICON_EXTENSIONS: Record<string, string> = ${JSON.stringify(entries, null, 2)}

/** Public path for a bundled icon, or null when we ship none for this slug. */
export function bundledConnectorIcon(connector: string): string | null {
  const extension = ICON_EXTENSIONS[connector]
  return extension ? \`/connectors/\${connector}\${extension}\` : null
}
`

writeFileSync(join("lib", "connector-icon-manifest.ts"), body)
console.log(`wrote lib/connector-icon-manifest.ts (${Object.keys(entries).length} icons)`)
