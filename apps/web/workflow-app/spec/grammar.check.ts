import { readFileSync } from "node:fs"
import { resolve } from "node:path"
import { z } from "zod"

import { LEAD_PIPELINE } from "./fixtures/lead-pipeline"
import { Binding, DEFS, Element, Interface, Predicate, Source } from "./grammar"

/**
 * Proves the zod mirror covers the backend grammar and nothing else.
 * Run: `pnpm dlx tsx workflow-app/spec/grammar.check.ts [path/to/golden.json]`
 */

const golden = JSON.parse(
  readFileSync(
    process.argv[2] ??
      resolve(__dirname, "../../../repkate-platform-backend/tests/architecture/interface_schema.golden.json"),
    "utf8",
  ),
) as { $defs: Record<string, Def>; properties: Record<string, Def> }

type Def = Record<string, unknown> & {
  example?: unknown
  properties?: Record<string, Def>
  additionalProperties?: Def
  items?: Def
  discriminator?: { mapping: Record<string, string> }
}

const failures: string[] = []
const check = (ok: boolean, message: string) => {
  if (!ok) failures.push(message)
}
const sorted = (xs: Iterable<string>) => [...xs].sort()
const same = (a: Iterable<string>, b: Iterable<string>) => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b))

// 1. Every $defs name is mirrored, and every mirrored name is a $def.
const goldenNames = Object.keys(golden.$defs)
const zodNames = Object.keys(DEFS)
check(same(goldenNames, zodNames), `defs differ: golden-only ${goldenNames.filter((n) => !zodNames.includes(n))}, zod-only ${zodNames.filter((n) => !goldenNames.includes(n))}`)

// 2. Discriminator values match per union.
const literals = (union: z.ZodType, key: string) =>
  (union as z.ZodDiscriminatedUnion).def.options.map((o) => String((o as z.ZodObject).shape[key].def.values[0]))
const mapping = (def: Def | undefined) => Object.keys(def?.discriminator?.mapping ?? {})
const unions: [string, string[], string[]][] = [
  ["blocks", mapping(golden.$defs.Layout.properties?.elements.additionalProperties), literals(Element, "type")],
  ["sources", mapping(golden.properties.sources.additionalProperties), literals(Source, "kind")],
  ["actions", mapping(golden.$defs.ActionItem.properties?.press), literals(Binding, "action")],
  ["predicates", mapping(golden.$defs.Records.properties?.where.items), literals(Predicate, "kind")],
]
for (const [name, fromGolden, fromZod] of unions) {
  check(fromGolden.length > 0 && same(fromGolden, fromZod), `${name} differ: golden ${sorted(fromGolden)} vs zod ${sorted(fromZod)}`)
}

// 3. Every example the backend ships parses under its mirror.
let examples = 0
for (const [name, def] of Object.entries(golden.$defs)) {
  if (def.example === undefined) continue
  examples++
  const result = DEFS[name]?.safeParse(def.example)
  check(!!result?.success, `${name} example rejected: ${result?.error?.message}`)
}

// 4. The pipeline fixture is a valid Interface.
const fixture = Interface.safeParse(LEAD_PIPELINE)
check(fixture.success, `fixture rejected: ${fixture.error?.message}`)

if (failures.length) {
  console.error(failures.join("\n"))
  process.exit(1)
}
console.log(`grammar mirror OK: ${zodNames.length} defs, ${unions.length} unions, ${examples} examples, fixture parses`)
