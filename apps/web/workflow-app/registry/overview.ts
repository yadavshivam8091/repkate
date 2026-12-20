import { formatDateTime } from "@/lib/format"
import type { AppTile, AppView, SectionView } from "@/workflow-app/server/api"
import type { SectionSpec } from "./spec"

/** "Complaint" → "complaints"; enough for business nouns. */
export function plural(word: string): string {
  const w = word.trim()
  if (/[^aeiou]y$/i.test(w)) return w.slice(0, -1) + "ies"
  if (/(s|x|z|ch|sh)$/i.test(w)) return w + "es"
  return w + "s"
}

const DEFAULT_EMPTY = "Nothing here yet."

/** The section's own word for its empty state, when the spec left the default. */
export function emptyLabelFor(spec: Partial<SectionSpec>, label: string): string {
  const entity = spec.entity_label?.trim()
  if (label !== DEFAULT_EMPTY || !entity) return label
  return `No ${plural(entity).toLowerCase()} yet`
}

const startOfToday = () => new Date(new Date().toDateString()).getTime()

/** Rows touched today across `sections`, or null when a truncated page hides
 *  rows that may also be from today — a "—" beats a number quietly too low. */
function arrivedToday(sections: SectionView[]): number | null {
  const since = startOfToday()
  let total = 0
  for (const section of sections) {
    const today = section.rows.filter((r) => r.updated_at && Date.parse(r.updated_at) >= since)
    const oldest = section.rows.at(-1)?.updated_at
    if (section.total_rows > section.rows.length && (!oldest || Date.parse(oldest) >= since)) return null
    total += today.length
  }
  return total
}

const ORDER = ["held", "needs_you", "failed", "next_run", "arrived_today", "ran_today", "not_set_up", "planned"]

/** Overview's figures, composed from what the app's parts DO — not one fixed
 *  row for every app. Server tiles stay; these relabel and add to them. */
export function overviewTiles(view: AppView): AppTile[] {
  const tiles = [...view.tiles]
  const specs = view.sections.map((s) => s.spec as Partial<SectionSpec>)
  const entities = [...new Set(specs.map((s) => s.entity_label?.trim()).filter(Boolean))]
  const held = tiles.find((t) => t.id === "held")
  if (held && entities.length === 1) held.label = plural(entities[0]!)

  const live = view.sections.filter((s) => s.is_live)
  const scheduled = live.filter((s) => s.next_run_at).sort((a, b) => a.next_run_at!.localeCompare(b.next_run_at!))
  if (scheduled[0]) {
    tiles.push({
      id: "next_run", label: "Next run", value: formatDateTime(scheduled[0].next_run_at!),
      count: null, tone: "plain", note: scheduled.length > 1 ? scheduled[0].name : null,
    })
  }
  const arriving = live.filter((s) => s.is_automatic && !s.next_run_at)
  if (arriving.length) {
    const n = arrivedToday(arriving)
    tiles.push({
      id: "arrived_today", label: "Arrived today", value: n === null ? "—" : String(n),
      count: n, tone: "plain", note: null,
    })
  }
  // An app fed by hand has no "ran today" worth a card until something ran.
  const ran = tiles.findIndex((t) => t.id === "ran_today")
  if (ran >= 0 && !live.some((s) => s.is_automatic) && !tiles[ran].count) tiles.splice(ran, 1)

  return tiles.sort((a, b) => ORDER.indexOf(a.id) - ORDER.indexOf(b.id)).slice(0, 4)
}

/** Sections that move rows through stages, with a count per stage — null
 *  (drawn "—") while the section holds nothing to count. */
export function stageStrips(view: AppView): { id: string; name: string; tiles: { label: string; count: number | null }[] }[] {
  return view.sections.flatMap((section) => {
    const spec = section.spec as Partial<SectionSpec>
    const planned = spec.archetype === "tracker" ? spec.planned?.stages ?? [] : []
    const tiles = section.stage_tiles.length
      ? section.stage_tiles.map((t) => ({ label: t.label, count: section.total_rows ? t.count : null }))
      : planned.map((label) => ({ label, count: null }))
    return tiles.length ? [{ id: section.id, name: section.name, tiles }] : []
  })
}
