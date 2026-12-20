import { ActionForm } from "./action-form"
import { FeedList } from "./feed-list"
import { HistoryList } from "./history-list"
import { RowTable } from "./row-table"
import { emptyLabelFor } from "./overview"
import { StageTiles } from "./stage-tiles"
import { StatTiles } from "./stat-tiles"
import { isBoard, isFeed, isTable, type SectionSpec, type TrackerSection } from "./spec"
import { Board, CardGrid, Timeline } from "./views"
import { interfaceOf, sectionCtx } from "@/workflow-app/render/context"
import { LayoutRenderer } from "@/workflow-app/render/walk"
import type { SectionView } from "@/workflow-app/server/api"

/**
 * The registry dispatcher. Region ORDER is code, never authored:
 *
 *   tracker  ① tiles → ④ collection (row click opens ⑥ detail), with ⑤ as a
 *            header button — hidden when the section runs itself
 *   utility  ⑤ form (same hide rule) → history (same row-click detail)
 *
 * Region ② attention is P2's separate "Needs you" list, not part of a
 * section's own body. ③ controls is omitted while the rows endpoint has no
 * server-side search or filtering. An unknown archetype or collection variant
 * renders nothing, which is what keeps old specs valid when the registry grows.
 */
export function SectionBody({
  section,
  appId,
  slug,
  canRun,
  skeleton = false,
  role = null,
  fixture = null,
}: {
  section: SectionView
  appId: string
  slug: string
  canRun: boolean
  /** Preview only: draw placeholder rows rather than an empty message, so a
   *  gallery listing looks like an app instead of a void. */
  skeleton?: boolean
  /** The viewer's account role, for `$role` visibility. */
  role?: string | null
  /** Dev only: `?layout=<name>` swaps in a fixture interface. */
  fixture?: string | null
}) {
  const spec = section.spec as SectionSpec

  // interface.v2: a section with a layout renders through the walker; the
  // fixed dispatch below stays exactly as it was for every section without one.
  const iface = interfaceOf(spec, fixture)
  if (iface) {
    const own = sectionCtx(section)
    return (
      <LayoutRenderer
        iface={iface}
        ctx={{ appId, slug, role, canRun, skeleton, section: own, sections: [own] }}
      />
    )
  }

  const counts = countsOf(section)

  // A schedule/poller/webhook already feeds this section — a manual button
  // would only invite duplicate work, so the action is hidden rather than
  // merely disabled.
  const showAction = !section.is_automatic

  if (spec.archetype === "tracker") {
    const layout = layoutOf(spec, section)
    const columns = isTable(spec.collection)
      ? spec.collection.columns
      : isBoard(spec.collection)
        ? spec.collection.card_fields
        : []
    const emptyLabel = emptyLabelFor(
      spec,
      "empty_label" in spec.collection ? String(spec.collection.empty_label) : "Nothing here yet.",
    )
    const shared = {
      appId, sectionId: section.id, rows: section.rows, fields: columns, emptyLabel, skeleton,
    }
    // Empty tracker → the action IS the content, so it goes inline where a
    // person can see what to type. A button beside an empty table is a dead
    // end: nothing tells you the way in, which is exactly how "Check a GST
    // number" came out as a lone button with no field. Once rows exist the
    // table is the content and the action belongs back in the header.
    const inlineAction = section.rows.length === 0
    return (
      <div className="flex flex-col gap-4">
        {spec.action && showAction ? (
          inlineAction ? (
            <div className="rounded-xl border border-outline-variant bg-surface-container-lowest p-4">
              <ActionForm
                appId={appId}
                sectionId={section.id}
                slug={slug}
                label={spec.action.label}
                fields={spec.action.fields}
                mode="inline"
                disabled={!canRun}
              />
            </div>
          ) : (
            <div className="flex justify-end">
              <ActionForm
                appId={appId}
                sectionId={section.id}
                slug={slug}
                label={spec.action.label}
                fields={spec.action.fields}
                mode="dialog"
                disabled={!canRun}
              />
            </div>
          )
        ) : null}
        {/* Same rule as the app header: a tile that reads 0 because nothing has
            happened yet is worse than no tile — it looks like a broken
            dashboard rather than an empty one. */}
        <StatTiles tiles={section.rows.length > 0 ? (spec.tiles ?? []) : []} counts={counts} />
        <SummaryBlock spec={spec} rows={section.rows} />
        {/* Stage tiles count rows at each milestone, so with no rows every one
            of them reads 0 — the same broken-dashboard look, one row lower. */}
        {/* A board's lanes already carry the counts. */}
        <StageTiles tiles={section.rows.length > 0 && layout !== "board" ? section.stage_tiles : []} />
        {layout === "board" ? (
          <Board {...shared} lanes={lanesOf(spec, section)} />
        ) : layout === "cards" ? (
          <CardGrid {...shared} />
        ) : layout === "timeline" ? (
          <Timeline {...shared} />
        ) : layout === "feed" && isFeed(spec.collection) ? (
          <FeedList
            appId={appId}
            sectionId={section.id}
            feed={{ ...spec.collection, empty_label: emptyLabel }}
            rows={section.rows}
            total={section.total_rows}
            nextCursor={section.next_cursor}
          />
        ) : (
          <RowTable
            appId={appId}
            sectionId={section.id}
            columns={columns}
            rows={section.rows}
            emptyLabel={emptyLabel}
            skeleton={skeleton}
            total={section.total_rows}
            nextCursor={section.next_cursor}
          />
        )}
      </div>
    )
  }

  if (spec.archetype === "utility") {
    return (
      <div className="flex flex-col gap-5">
        {showAction ? (
          <div className="rounded-xl border border-outline-variant bg-surface-container-lowest p-4">
            <ActionForm
              appId={appId}
              sectionId={section.id}
              slug={slug}
              label={spec.form.label}
              fields={spec.form.fields}
              mode="inline"
              disabled={!canRun}
            />
          </div>
        ) : null}
        <HistoryList
          appId={appId}
          sectionId={section.id}
          columns={spec.history.columns}
          rows={section.rows}
          emptyLabel={emptyLabelFor(spec, spec.history.empty_label)}
          total={section.total_rows}
          nextCursor={section.next_cursor}
        />
      </div>
    )
  }

  return null
}

/** The author's `view` hint wins; then the designed collection; then a plan
 *  with stages is a board. A feed is only a feed when the spec says so. */
function layoutOf(spec: TrackerSection, section: SectionView) {
  if (spec.view && spec.view !== "table") return spec.view
  if (isFeed(spec.collection)) return "feed"
  if (spec.view === "table") return "table"
  if (isBoard(spec.collection)) return "board"
  if (spec.planned?.stages?.length) return "board"
  if (section.design_status === "planned" && section.stage_tiles.length) return "board"
  return "table"
}

/** Lane labels in stage order: the designed lanes, the plan's stages, or the
 *  stage tiles the server already counted. */
function lanesOf(spec: TrackerSection, section: SectionView): string[] {
  if (isBoard(spec.collection)) return spec.collection.lanes
  if (spec.planned?.stages?.length) return spec.planned.stages
  return section.stage_tiles.map((t) => t.label)
}

/** The digest above the rows — the newest row's value of the named field.
 *  The VALUE was computed by the workflow (a compose or agent step); the spec
 *  only said it is worth showing and what to call it. Absent, non-text, or an
 *  empty section all render nothing: a summary slot must never fabricate. */
function SummaryBlock({ spec, rows }: { spec: SectionSpec; rows: { fields: Record<string, unknown> }[] }) {
  if (spec.archetype !== "tracker" || !spec.summary) return null
  const value = rows[0]?.fields[spec.summary.field]
  if (typeof value !== "string" || !value.trim()) return null
  return (
    <div className="rounded-xl border border-outline-variant bg-surface-container-lowest px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
        {spec.summary.label}
      </p>
      <p className="mt-1 whitespace-pre-line text-[13px] leading-relaxed text-on-surface">
        {value}
      </p>
    </div>
  )
}

/** Tile aggregates. Total and attention are server-side (`total_rows`,
 *  `attention_rows` — plain SQL). ok/pending are not: unlike attention
 *  (`status == 'failed'`), "ok" needs "completed AND no failed step inside
 *  it", which is not an indexed predicate — so they can only be counted from
 *  the rows in hand, and read "—" once the list is truncated rather than
 *  reporting a number that is quietly wrong.
 *  ponytail: a `last_completed_step_id`-style column for this if it turns out
 *  to matter — not built until a real page needs an exact ok/pending split
 *  past the first page. */
function countsOf(section: SectionView) {
  const complete = section.total_rows <= section.rows.length
  return {
    total: section.total_rows,
    attention: section.attention_rows,
    ok: complete ? section.rows.filter((row) => row.state === "ok").length : null,
    pending: complete ? section.rows.filter((row) => row.state === "pending").length : null,
  }
}
