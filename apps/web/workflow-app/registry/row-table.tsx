"use client"

import { useEffect, useState, useTransition } from "react"

import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { StatusChip } from "@/components/ui/status-chip"
import { APP_STATE_META, statusMeta } from "@/lib/status"
import { formatDateTime, formatINR } from "@/lib/format"
import { loadMoreRowsAction } from "@/workflow-app/server/actions"
import type { AppRecord } from "@/workflow-app/server/api"
import { RowDetailSheet } from "./row-detail-sheet"
import type { Column } from "./spec"

const EMPTY = <span className="text-muted-foreground">—</span>

/**
 * Registry component ②: the collection. Columns come from the spec, everything
 * else — 13px type, ~40px rows, borders, no zebra — is the fixed skeleton.
 *
 * Search and filters are absent on purpose: they must execute against the
 * stored rows server-side, and the endpoint takes no query params yet. A box
 * that only filters the rows already loaded would lie about the rest.
 *
 * Paging and row expand ARE wired: `nextCursor` continues past the embedded
 * page one section at a time (never the whole dashboard); a click opens the
 * row's milestone timeline, fetched only then.
 */
export function RowTable({
  appId,
  sectionId,
  columns,
  rows: initialRows,
  emptyLabel,
  skeleton = false,
  total,
  nextCursor: initialCursor,
  onOpenRow,
  onLoadMore,
  rowActions,
  selected,
  onSelect,
}: {
  appId: string
  sectionId: string
  columns: Column[]
  rows: AppRecord[]
  emptyLabel: string
  /** Render placeholder bars instead of an empty message. Preview only. */
  skeleton?: boolean
  total: number
  nextCursor: string | null
  /** Open the row somewhere else (a page-level detail sheet) instead of here. */
  onOpenRow?: (ref: string) => void
  /** The caller owns the rows and the paging; `rows`/`nextCursor` are live props. */
  onLoadMore?: () => void
  /** Drawn in a trailing cell; clicks there never open the row. */
  rowActions?: (row: AppRecord) => React.ReactNode
  /** Picking rows is on when `onSelect` is given; `selected` holds the keys. */
  selected?: string[]
  onSelect?: (keys: string[]) => void
}) {
  const [loaded, setRows] = useState(initialRows)
  const [loadedCursor, setCursor] = useState(initialCursor)
  const [pending, startTransition] = useTransition()
  const [openRef, setOpenRef] = useState<string | null>(null)
  const rows = onLoadMore ? initialRows : loaded
  const cursor = onLoadMore ? initialCursor : loadedCursor
  const open = onOpenRow ?? setOpenRef

  const picked = new Set(selected ?? [])
  const allPicked = rows.length > 0 && rows.every((row) => picked.has(row.ref))

  // Rows that went away cannot stay picked.
  useEffect(() => {
    if (!onSelect || !selected?.length) return
    const present = new Set(rows.map((row) => row.ref))
    const kept = selected.filter((ref) => present.has(ref))
    if (kept.length !== selected.length) onSelect(kept)
  }, [rows, selected, onSelect])

  const pick = (ref: string, on: boolean) =>
    onSelect?.(on ? [...picked, ref] : (selected ?? []).filter((key) => key !== ref))

  const loadMore = () => {
    if (!cursor) return
    if (onLoadMore) return onLoadMore()
    startTransition(async () => {
      const page = await loadMoreRowsAction(appId, sectionId, cursor)
      if (page) {
        setRows((current) => [...current, ...page.rows])
        setCursor(page.next_cursor)
      }
    })
  }

  if (rows.length === 0) {
    // PREVIEW: skeleton rows under the real columns. An empty frame reads as
    // broken, and sampled rows would read as someone else's real records — bars
    // read as "this is where data goes" and can be mistaken for neither.
    // Notion and Webflow solve this by shipping sample content IN the template;
    // until publishing can redact, this is the honest equivalent.
    if (skeleton) {
      return (
        <div className="overflow-hidden rounded-xl border border-outline-variant">
          <Table className="text-[13px]">
            <TableHeader>
              <TableRow>
                {columns.map((column) => (
                  <TableHead
                    key={column.name}
                    className="h-9 text-xs font-semibold uppercase tracking-wider text-muted-foreground"
                  >
                    {column.label}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {Array.from({ length: 4 }).map((_, rowIndex) => (
                <TableRow key={rowIndex} className="h-10">
                  {columns.map((column, columnIndex) => (
                    <TableCell key={column.name}>
                      <span
                        aria-hidden
                        className="block h-2 rounded-full bg-on-surface-variant/15"
                        // Varied widths so it reads as CONTENT rather than a
                        // loading bar; deterministic, so it does not shimmer
                        // differently on every render.
                        style={{ width: `${[68, 46, 54, 38, 60][(rowIndex + columnIndex) % 5]}%` }}
                      />
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="border-t border-outline-variant bg-surface-container/40 px-4 py-2 text-center text-xs text-muted-foreground">
            {emptyLabel}
          </p>
        </div>
      )
    }
    return (
      <p className="rounded-xl border border-dashed border-outline-variant px-4 py-6 text-center text-sm text-muted-foreground">
        {emptyLabel}
      </p>
    )
  }

  return (
    <div className="overflow-hidden rounded-xl border border-outline-variant">
      <Table className="text-[13px]">
        <TableHeader>
          <TableRow>
            {onSelect ? (
              <TableHead className="h-9 w-9">
                <input
                  type="checkbox"
                  className="size-3.5 accent-primary align-middle"
                  aria-label={allPicked ? "Clear all" : "Pick all shown"}
                  checked={allPicked}
                  onChange={(event) => onSelect(event.target.checked ? rows.map((row) => row.ref) : [])}
                />
              </TableHead>
            ) : null}
            {columns.map((column) => (
              <TableHead
                key={column.name}
                className={
                  "h-9 text-xs font-semibold uppercase tracking-wider text-muted-foreground" +
                  (NUMERIC_KINDS.has(column.kind) ? " text-right" : "")
                }
              >
                {column.label}
              </TableHead>
            ))}
            {rowActions ? <TableHead className="h-9" /> : null}
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((row) => (
            <TableRow
              key={row.ref}
              className="h-10 cursor-pointer hover:bg-surface-container-lowest"
              onClick={() => open(row.ref)}
            >
              {onSelect ? (
                <TableCell className="py-1.5" onClick={(event) => event.stopPropagation()}>
                  <input
                    type="checkbox"
                    className="size-3.5 accent-primary align-middle"
                    aria-label={`Pick ${row.title ?? row.subject}`}
                    checked={picked.has(row.ref)}
                    onChange={(event) => pick(row.ref, event.target.checked)}
                  />
                </TableCell>
              ) : null}
              {columns.map((column) => (
                <TableCell key={column.name} className="py-1.5">
                  {cell(row, column)}
                </TableCell>
              ))}
              {rowActions ? (
                <TableCell className="py-1.5 text-right" onClick={(event) => event.stopPropagation()}>
                  <span className="inline-flex flex-wrap justify-end gap-1">{rowActions(row)}</span>
                </TableCell>
              ) : null}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {cursor ? (
        <button
          type="button"
          onClick={loadMore}
          disabled={pending}
          className="w-full border-t border-outline-variant px-3 py-2 text-center text-xs font-medium text-primary hover:bg-surface-container-lowest disabled:opacity-60"
        >
          {pending ? "Loading…" : "Load more"}
        </button>
      ) : total > rows.length ? (
        <p className="border-t border-outline-variant px-3 py-2 text-xs text-muted-foreground">
          Showing all {rows.length} of {total}.
        </p>
      ) : null}
      {onOpenRow ? null : (
        <RowDetailSheet
          appId={appId}
          sectionId={sectionId}
          rowRef={openRef}
          onOpenChange={(open) => !open && setOpenRef(null)}
        />
      )}
    </div>
  )
}

/** Kinds whose values are figures — right-aligned so columns of them line up
 *  and a wrong digit is visible. */
const NUMERIC_KINDS = new Set(["currency", "quantity"])

function cell(row: AppRecord, column: Column) {
  const value = row.fields[column.name]
  switch (column.kind) {
    // ── Semantic kinds: the tag says what the value IS; this switch is the
    //    design system deciding how each one looks. A missing value is always
    //    an honest blank, never a guess.
    case "currency":
      return value === null || value === undefined || value === "" ? (
        EMPTY
      ) : (
        <span className="block text-right font-medium tabular-nums">{formatINR(value)}</span>
      )
    case "quantity":
      return value === null || value === undefined || value === "" ? (
        EMPTY
      ) : (
        <span className="block text-right tabular-nums">{String(value)}</span>
      )
    case "timestamp":
      return typeof value === "string" && value ? (
        <span className="text-muted-foreground">{formatDateTime(value)}</span>
      ) : (
        EMPTY
      )
    case "person":
      return typeof value === "string" && value ? (
        <span className="font-medium">{value}</span>
      ) : (
        EMPTY
      )
    case "reference":
      return typeof value === "string" && value ? (
        <span className="font-mono text-xs text-muted-foreground">{value}</span>
      ) : (
        EMPTY
      )
    case "badge":
      return typeof value === "string" && value ? (
        <span className="inline-block rounded-full bg-surface-container px-2 py-0.5 text-[11px] font-medium text-on-surface-variant">
          {value}
        </span>
      ) : (
        EMPTY
      )
    case "phone":
    case "email":
      return typeof value === "string" && value ? (
        <span className="tabular-nums text-muted-foreground">{value}</span>
      ) : (
        EMPTY
      )
    case "link":
      return typeof value === "string" && value ? (
        // The row click opens the detail sheet, so the link must not bubble.
        <a
          href={value}
          target="_blank"
          rel="noopener noreferrer"
          onClick={(event) => event.stopPropagation()}
          className="max-w-[16rem] truncate text-primary underline underline-offset-2"
        >
          {value.replace(/^https?:\/\//, "")}
        </a>
      ) : (
        EMPTY
      )
    case "text":
      return typeof value === "string" && value ? (
        <span className="line-clamp-2 max-w-[28rem] whitespace-normal">{value}</span>
      ) : (
        EMPTY
      )
    case "subject":
      return (
        <span className="flex flex-col">
          <span className="font-medium">{row.title ?? row.subject}</span>
          {row.title ? (
            <span className="text-[11px] text-muted-foreground">{row.subject}</span>
          ) : null}
        </span>
      )
    case "stage":
      // The wording is the stage's; the tone is the row's state.
      return row.stage_label ? (
        <StatusChip
          size="xs"
          meta={{ ...statusMeta(APP_STATE_META, row.state, "pending"), label: row.stage_label }}
        />
      ) : (
        EMPTY
      )
    case "state":
      return <StatusChip size="xs" meta={statusMeta(APP_STATE_META, row.state, "pending")} />
    case "updated":
      return row.updated_at ? (
        <span className="text-muted-foreground">{formatDateTime(row.updated_at)}</span>
      ) : (
        EMPTY
      )
    default:
      return text(row.fields[column.name])
  }
}

/** A value that never arrived renders as an honest blank, never as a guess. */
function text(value: unknown) {
  if (value === null || value === undefined || value === "") return EMPTY
  if (typeof value === "object") {
    // A binding can legitimately land on a structure — a workflow step whose
    // schema says "string or object" and returns the object. `String(value)`
    // would print "[object Object]", so show its plain values instead. The full
    // shape belongs in the detail sheet, not a 13px cell.
    const summary = leaves(value).slice(0, 3).join(" · ")
    return summary ? <span>{summary}</span> : EMPTY
  }
  return <span>{String(value)}</span>
}

/** Every primitive inside a nested value, in order, as display strings. */
function leaves(value: unknown): string[] {
  if (value === null || value === undefined || value === "") return []
  if (typeof value !== "object") return [String(value)]
  return Object.values(value as Record<string, unknown>).flatMap(leaves)
}
