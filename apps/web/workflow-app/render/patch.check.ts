import { LEAD_PIPELINE } from "@/workflow-app/spec/fixtures/lead-pipeline"
import { Interface } from "@/workflow-app/spec/grammar"
import { apply, type Patch } from "./patch"

/**
 * Proves a screen streamed line by line draws all the way through: every
 * half-finished page is still a valid screen, and the last one is the whole
 * thing. Run: `pnpm dlx tsx workflow-app/render/patch.check.ts`
 */

type Element = { children?: readonly string[] }

/** The same lines the backend sends (agui_stream.py::layout_patches). */
function lines(iface: typeof LEAD_PIPELINE): Patch[] {
  const layout = iface.layout as { root: string; elements: Record<string, Element> }
  const order: string[] = []
  const stack = [layout.root]
  while (stack.length) {
    const id = stack.shift() as string
    const element = layout.elements[id]
    if (!element || order.includes(id)) continue
    order.push(id)
    stack.unshift(...(element.children ?? []))
  }
  return [
    {
      op: "replace",
      path: "",
      value: {
        sources: iface.sources,
        layout: { root: layout.root, elements: {}, state: {} },
        detail: (iface as { detail?: unknown }).detail ?? null,
      },
    },
    ...order.map((id) => ({
      op: "add",
      path: `/layout/elements/${id}`,
      value: layout.elements[id],
    })),
  ]
}

const failures: string[] = []
const patches = lines(LEAD_PIPELINE)
let screen: Record<string, unknown> | null = null

patches.forEach((patch, index) => {
  screen = apply(screen, patch)
  const parsed = Interface.safeParse(screen)
  if (!parsed.success) failures.push(`line ${index} (${patch.path}) left an undrawable screen`)
})

const elements = (screen as unknown as { layout: { elements: Record<string, unknown> } } | null)?.layout.elements
if (Object.keys(elements ?? {}).length !== Object.keys(LEAD_PIPELINE.layout.elements).length) {
  failures.push("the finished screen is not the whole screen")
}

// A line for a path that isn't there changes nothing.
if (apply(screen, { op: "add", path: "/nowhere/at/all", value: 1 }) !== screen) {
  failures.push("an unusable line should leave the screen alone")
}

if (failures.length) {
  console.error(failures.join("\n"))
  process.exit(1)
}
console.log(`patch check OK: ${patches.length} lines, every one drawable`)
