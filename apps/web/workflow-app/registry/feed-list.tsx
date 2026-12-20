"use client"

import { useState, useTransition } from "react"

import { StatusChip } from "@/components/ui/status-chip"
import { APP_STATE_META, statusMeta } from "@/lib/status"
import { formatDateTime } from "@/lib/format"
import { loadMoreRowsAction } from "@/workflow-app/server/actions"
import type { AppRecord } from "@/workflow-app/server/api"
import { RowDetailSheet } from "./row-detail-sheet"
import type { FeedView } from "./spec"

/**
 * Registry component ④, feed variant: rows as messages — who said what, when.
 *
 * For sections whose rows arrive as communication (WhatsApp, reviews, email),
 * where a table would bury the one thing that matters: the words. The spec
 * only NAMED the roles; everything visual here — the who/when line, the body
 * given room to wrap, the quiet rule between items — is this component's.
 *
 * Same paging and row-expand contract as RowTable, one section at a time.
 */
export function FeedList({
  appId,
  sectionId,
  feed,
  rows: initialRows,
  total,
  nextCursor: initialCursor,
}: {
  appId: string
  sectionId: string
  feed: FeedView
  rows: AppRecord[]
  total: number
  nextCursor: string | null
}) {
  const [rows, setRows] = useState(initialRows)
  const [cursor, setCursor] = useState(initialCursor)
  const [pending, startTransition] = useTransition()
  const [openRef, setOpenRef] = useState<string | null>(null)

  const loadMore = () => {
    if (!cursor) return
    startTransition(async () => {
      const page = await loadMoreRowsAction(appId, sectionId, cursor)
      if (page) {
        setRows((current) => [...current, ...page.rows])
        setCursor(page.next_cursor)
      }
    })
  }

  if (rows.length === 0) {
    return (
      <p className="rounded-xl border border-dashed border-outline-variant px-4 py-6 text-center text-sm text-muted-foreground">
        {feed.empty_label}
      </p>
    )
  }

  return (
    <div className="overflow-hidden rounded-xl border border-outline-variant">
      <ul className="divide-y divide-outline-variant">
        {rows.map((row) => {
          const body = asText(row.fields[feed.body])
          const who = feed.who ? asText(row.fields[feed.who]) : null
          // The role when named, else the row's own clock — never nothing.
          const when = (feed.when && asText(row.fields[feed.when])) || row.updated_at
          const tag = feed.tag ? asText(row.fields[feed.tag]) : null
          return (
            <li key={row.ref}>
              <button
                type="button"
                onClick={() => setOpenRef(row.ref)}
                className="flex w-full flex-col gap-1 px-4 py-3 text-left hover:bg-surface-container-lowest"
              >
                <span className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5">
                  {who ? <span className="text-[13px] font-medium">{who}</span> : null}
                  {tag ? (
                    <span className="rounded-full bg-surface-container px-2 py-0.5 text-[11px] font-medium text-on-surface-variant">
                      {tag}
                    </span>
                  ) : null}
                  {/* Attention earns its chip; a routine message stays quiet. */}
                  {row.state === "attention" ? (
                    <StatusChip size="xs" meta={statusMeta(APP_STATE_META, row.state, "pending")} />
                  ) : null}
                  <span className="ml-auto text-[11px] tabular-nums text-muted-foreground">
                    {when ? formatDateTime(when) : null}
                  </span>
                </span>
                <span className="line-clamp-3 whitespace-pre-line text-[13px] leading-relaxed text-on-surface">
                  {body || <span className="text-muted-foreground">—</span>}
                </span>
              </button>
            </li>
          )
        })}
      </ul>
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
      <RowDetailSheet
        appId={appId}
        sectionId={sectionId}
        rowRef={openRef}
        onOpenChange={(open) => !open && setOpenRef(null)}
      />
    </div>
  )
}

/** A role that landed on a structure shows nothing rather than noise — the
 *  full shape belongs in the detail sheet. */
function asText(value: unknown): string | null {
  if (value === null || value === undefined || typeof value === "object") return null
  const text = String(value)
  return text || null
}
