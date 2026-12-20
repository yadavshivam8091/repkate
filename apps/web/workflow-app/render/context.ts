import { plural } from "@/workflow-app/registry/overview"
import { isBoard, isTable, type Column, type SectionSpec } from "@/workflow-app/registry/spec"
import type { AppRecord, SectionView } from "@/workflow-app/server/api"
import { LEAD_PIPELINE } from "@/workflow-app/spec/fixtures/lead-pipeline"
import type { Source } from "@/workflow-app/spec/grammar"

/** What a layout's blocks know about one section — plain data, safe to hand to the client. */
export type SectionCtx = {
  id: string
  name: string
  entity: string
  columns: Column[]
  stageTiles: { label: string; count: number | null }[]
  lanes: string[]
  rows: AppRecord[]
}

/** Everything the renderer needs beyond the interface itself. */
export type RenderCtx = {
  appId: string
  slug: string
  /** The viewer's account role; null hides nothing. */
  role: string | null
  canRun: boolean
  skeleton: boolean
  /** The page's own section; null on the app overview. */
  section: SectionCtx | null
  sections: SectionCtx[]
}

/** Dev-only interfaces swapped in by `?layout=<name>` on a section page. */
const FIXTURES: Record<string, unknown> = { pipeline: LEAD_PIPELINE }

/** The section's interface.v2 when it has one, else null (today's rendering). */
export function interfaceOf(spec: Partial<SectionSpec>, fixture?: string | null): unknown {
  if (fixture && process.env.NODE_ENV !== "production" && fixture in FIXTURES) return FIXTURES[fixture]
  if (!spec.layout) return null
  return { sources: spec.sources ?? {}, layout: spec.layout, detail: spec.detail ?? null }
}

export function sectionCtx(section: SectionView): SectionCtx {
  const spec = section.spec
  const entity = spec.entity_label?.trim() || "Record"
  const declared: Column[] =
    spec.archetype === "tracker" && spec.collection
      ? isTable(spec.collection)
        ? spec.collection.columns
        : isBoard(spec.collection)
          ? spec.collection.card_fields
          : []
      : spec.archetype === "utility"
        ? spec.history?.columns ?? []
        : []
  const natives: Column[] = [
    { name: "subject", label: entity, kind: "subject" },
    { name: "stage", label: "Stage", kind: "stage" },
    { name: "state", label: "Status", kind: "state" },
    { name: "updated", label: "Updated", kind: "updated" },
  ]
  const columns = [...declared, ...natives.filter((n) => !declared.some((c) => c.name === n.name))]
  const planned = spec.archetype === "tracker" ? spec.planned?.stages ?? [] : []
  const lanes =
    spec.archetype === "tracker" && spec.collection && isBoard(spec.collection)
      ? spec.collection.lanes
      : planned.length
        ? planned
        : section.stage_tiles.map((t) => t.label)
  return {
    id: section.id,
    name: section.name,
    entity,
    columns,
    stageTiles: section.stage_tiles.map((t) => ({ label: t.label, count: section.total_rows ? t.count : null })),
    lanes,
    rows: section.rows,
  }
}

/** A named column, or an untyped one so an unknown name still draws. */
export function columnOf(section: SectionCtx, name: string): Column {
  return section.columns.find((c) => c.name === name) ?? { name, label: name, kind: "field" }
}

export function emptyFor(entity: string): string {
  return `No ${plural(entity).toLowerCase()} yet`
}

/** The section a source reads: the one it names, else the page's own. */
export function sectionFor(ctx: RenderCtx, source: Source | undefined): SectionCtx | null {
  if (!source?.section) return ctx.section
  return ctx.sections.find((s) => s.id === source.section || s.name === source.section) ?? null
}
