/**
 * The RFC 6902 lines a composed screen arrives in (agui_stream.py::layout_patches).
 * Only `add` and `replace` are ever sent, so only those are applied.
 */

export type Patch = { op?: unknown; path?: unknown; value?: unknown }
export type Screen = Record<string, unknown>

/** One line, applied: an empty path starts a fresh page, everything else sets
 *  one value. An unusable path leaves the page exactly as it was. */
export function apply(screen: Screen | null, patch: Patch): Screen | null {
  const path = String(patch.path ?? "")
  if (!path) return (patch.value ?? null) as Screen | null
  if (!screen) return screen
  const keys = path.split("/").slice(1).map((key) => key.replace(/~1/g, "/").replace(/~0/g, "~"))
  const next = structuredClone(screen)
  let node: Record<string, unknown> = next
  for (const key of keys.slice(0, -1)) {
    const child = node[key]
    if (typeof child !== "object" || child === null) return screen
    node = child as Record<string, unknown>
  }
  node[keys[keys.length - 1]] = patch.value
  return next
}
