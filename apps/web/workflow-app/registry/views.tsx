"use client"

import { useState } from "react"

import { StatusChip } from "@/components/ui/status-chip"
import { APP_STATE_META, statusMeta } from "@/lib/status"
import { formatDateTime, formatINR, relativeTime } from "@/lib/format"
import type { AppRecord } from "@/workflow-app/server/api"
import { cn } from "@/lib/utils"
import { RowDetailSheet } from "./row-detail-sheet"
import type { Column } from "./spec"

/**
 * The three non-table layouts a section can ask for: a board of lanes, a grid
 * of cards, a timeline. One card, one detail sheet, shared by all three.
 */

type Shared = {
  appId: string
  sectionId: string
  rows: AppRecord[]
  /** Fields drawn on a card — subject/state/stage/updated are drawn anyway. */
  fields: Column[]
  emptyLabel: string
  skeleton?: boolean
  /** Open the row somewhere else (a page-level detail sheet) instead of here. */
  onOpen?: (ref: string) => void
  /** Drawn under each card; clicks there never open the row. */
  rowActions?: (row: AppRecord) => React.ReactNode
}

const CARD_KINDS = new Set(["subject", "state", "stage", "updated"])

function useDetail(appId: string, sectionId: string, onOpen?: (ref: string) => void) {
  const [openRef, setOpenRef] = useState<string | null>(null)
  if (onOpen) return { open: onOpen, sheet: null }
  const sheet = (
    <RowDetailSheet
      appId={appId}
      sectionId={sectionId}
      rowRef={openRef}
      onOpenChange={(open) => !open && setOpenRef(null)}
    />
  )
  return { open: setOpenRef, sheet }
}

function value(row: AppRecord, column: Column): string {
  const raw = row.fields[column.name]
  if (raw === null || raw === undefined || raw === "") return "—"
  if (column.kind === "currency") return formatINR(raw)
  if (column.kind === "timestamp" && typeof raw === "string") return formatDateTime(raw)
  return typeof raw === "object" ? Object.values(raw as object).join(" · ") : String(raw)
}

function RecordCard({
  row,
  fields,
  onOpen,
  actions,
}: {
  row: AppRecord
  fields: Column[]
  onOpen: (ref: string) => void
  actions?: React.ReactNode
}) {
  const shown = fields.filter((f) => !CARD_KINDS.has(f.kind)).slice(0, 3)
  const card = (
    <button
      type="button"
      onClick={() => onOpen(row.ref)}
      className="flex w-full flex-col gap-2 rounded-lg border border-outline-variant bg-card p-3 text-left text-[13px] hover:border-primary/40 hover:bg-surface-container-lowest"
    >
      <span className="flex items-start justify-between gap-2">
        <span className="min-w-0">
          <span className="block truncate font-medium">{row.title ?? row.subject}</span>
          {row.title ? (
            <span className="block truncate text-[11px] text-muted-foreground">{row.subject}</span>
          ) : null}
        </span>
        <StatusChip size="xs" meta={statusMeta(APP_STATE_META, row.state, "pending")} />
      </span>
      {shown.length ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
          {shown.map((f) => (
            <div key={f.name} className="contents">
              <dt className="text-muted-foreground">{f.label}</dt>
              <dd className="truncate tabular-nums">{value(row, f)}</dd>
            </div>
          ))}
        </dl>
      ) : null}
      {row.updated_at ? (
        <span className="text-[11px] text-muted-foreground">{relativeTime(row.updated_at)}</span>
      ) : null}
    </button>
  )
  if (!actions) return card
  return (
    <div className="flex flex-col gap-1">
      {card}
      <div className="flex flex-wrap gap-1 px-1">{actions}</div>
    </div>
  )
}

function SkeletonCard({ seed }: { seed: number }) {
  return (
    <div aria-hidden className="flex flex-col gap-2 rounded-lg border border-outline-variant bg-card p-3">
      <span className="block h-2 rounded-full bg-on-surface-variant/15" style={{ width: `${[70, 52, 60][seed % 3]}%` }} />
      <span className="block h-2 rounded-full bg-on-surface-variant/10" style={{ width: `${[40, 62, 46][seed % 3]}%` }} />
    </div>
  )
}

function Empty({ label }: { label: string }) {
  return (
    <p className="rounded-xl border border-dashed border-outline-variant px-4 py-6 text-center text-sm text-muted-foreground">
      {label}
    </p>
  )
}

export function Board({
  lanes,
  appId,
  sectionId,
  rows,
  fields,
  emptyLabel,
  skeleton,
  onOpen,
  rowActions,
  laneOf,
}: Shared & { lanes: string[]; laneOf?: (row: AppRecord) => string }) {
  const detail = useDetail(appId, sectionId, onOpen)
  const byLane = new Map<string, AppRecord[]>(lanes.map((lane) => [lane, []]))
  for (const row of rows) {
    const lane = laneOf ? laneOf(row) : row.stage_label ?? row.stage ?? ""
    if (!byLane.has(lane)) byLane.set(lane, [])
    byLane.get(lane)!.push(row)
  }
  if (lanes.length === 0) return <Empty label={emptyLabel} />
  return (
    <div className="flex flex-col gap-3">
      <div className="grid gap-3 overflow-x-auto" style={{ gridTemplateColumns: `repeat(${byLane.size}, minmax(11rem, 1fr))` }}>
        {[...byLane.entries()].map(([lane, cards], i) => (
          <section key={lane || "—"} className="flex min-w-0 flex-col gap-2 rounded-xl border-t-2 border-primary bg-surface-container/50 p-2">
            <header className="flex items-center justify-between px-1 pt-1">
              <span className="truncate text-xs font-semibold uppercase tracking-wider text-primary">{lane || "—"}</span>
              <span className="text-xs tabular-nums text-muted-foreground">{skeleton ? "—" : cards.length}</span>
            </header>
            {skeleton && i < 2 ? <SkeletonCard seed={i} /> : null}
            {cards.map((row) => (
              <RecordCard key={row.ref} row={row} fields={fields} onOpen={detail.open} actions={rowActions?.(row)} />
            ))}
          </section>
        ))}
      </div>
      {rows.length === 0 && !skeleton ? <Empty label={emptyLabel} /> : null}
      {detail.sheet}
    </div>
  )
}

export function CardGrid({ appId, sectionId, rows, fields, emptyLabel, skeleton, onOpen, rowActions }: Shared) {
  const detail = useDetail(appId, sectionId, onOpen)
  if (rows.length === 0 && !skeleton) return <Empty label={emptyLabel} />
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {rows.map((row) => (
        <RecordCard key={row.ref} row={row} fields={fields} onOpen={detail.open} actions={rowActions?.(row)} />
      ))}
      {rows.length === 0 ? [0, 1, 2].map((i) => <SkeletonCard key={i} seed={i} />) : null}
      {detail.sheet}
    </div>
  )
}

export function Timeline({ appId, sectionId, rows, fields, emptyLabel, skeleton, onOpen }: Shared) {
  const detail = useDetail(appId, sectionId, onOpen)
  if (rows.length === 0) {
    return skeleton ? (
      <div className="flex flex-col gap-2">{[0, 1, 2].map((i) => <SkeletonCard key={i} seed={i} />)}</div>
    ) : (
      <Empty label={emptyLabel} />
    )
  }
  const shown = fields.filter((f) => !CARD_KINDS.has(f.kind)).slice(0, 2)
  return (
    <ol className="relative flex flex-col gap-0 border-l border-outline-variant pl-5">
      {rows.map((row) => (
        <li key={row.ref} className="relative py-2">
          <span
            className={cn(
              "absolute -left-[1.45rem] top-3.5 size-2.5 rounded-full ring-2 ring-background",
              statusMeta(APP_STATE_META, row.state, "pending").dot,
            )}
          />
          <button
            type="button"
            onClick={() => detail.open(row.ref)}
            className="flex w-full flex-wrap items-baseline gap-x-3 gap-y-1 rounded-md px-2 py-1 text-left text-[13px] hover:bg-surface-container-lowest"
          >
            <span className="font-medium">{row.title ?? row.subject}</span>
            {row.stage_label ? <span className="text-xs text-primary">{row.stage_label}</span> : null}
            {shown.map((f) => (
              <span key={f.name} className="text-xs text-muted-foreground">
                {f.label}: {value(row, f)}
              </span>
            ))}
            {row.updated_at ? (
              <span className="ml-auto text-[11px] text-muted-foreground">{formatDateTime(row.updated_at)}</span>
            ) : null}
          </button>
        </li>
      ))}
      {detail.sheet}
    </ol>
  )
}
