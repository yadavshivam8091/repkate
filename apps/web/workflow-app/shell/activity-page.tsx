"use client"

import { useMemo, useState } from "react"
import { Download, ListFilter, SlidersHorizontal } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ActivityTable } from "@/workflow-app/registry/activity-table"
import type { ActivityEntry, AppView } from "@/workflow-app/server/api"
import { formatDateTime } from "@/lib/format"

/**
 * The app's whole history: two filters, an export, and a table.
 *
 * It was two rows of pill chips, which turned four choices into eleven controls
 * and read as decoration. Two dropdowns say the same thing in a tenth of the
 * space and are the control the rest of RepKate already uses for filtering a
 * table.
 *
 * Client-side filtering over the page the server already sent: the whole point
 * of the export button is that a person wanting more than this page's history
 * gets a file rather than a paginator, and filtering what is already here costs
 * no round trip.
 */
export function ActivityPage({
  view,
  entries,
  viewerId,
}: {
  view: AppView
  entries: ActivityEntry[]
  /** Decides whether a decision reads "You" or "A teammate". */
  viewerId: string | null
}) {
  const [where, setWhere] = useState("all")
  const [what, setWhat] = useState("all")

  const shown = useMemo(
    () =>
      entries.filter(
        (entry) =>
          (where === "all" || entry.section_id === where) &&
          (what === "all" || entry.kind === what),
      ),
    [entries, where, what],
  )

  return (
    <main className="flex w-full flex-col gap-4 px-6 py-8 md:px-10">
      <section className="card-raised rounded-xl border border-outline-variant bg-card">
        <header className="flex flex-wrap items-center gap-2 px-4 py-3">
          <h2 className="ui-panel-title">Activity</h2>
          <span className="text-xs text-on-surface-variant tabular-nums">
            {shown.length === entries.length
              ? `${entries.length} entries`
              : `${shown.length} of ${entries.length}`}
          </span>

          <div className="ml-auto flex flex-wrap items-center gap-2">
            <Select value={where} onValueChange={setWhere}>
              <SelectTrigger className="w-[190px]">
                <SlidersHorizontal className="size-4" />
                <SelectValue placeholder="Where" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Everywhere</SelectItem>
                {view.sections.map((section) => (
                  <SelectItem key={section.id} value={section.id}>
                    {section.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>

            <Select value={what} onValueChange={setWhat}>
              <SelectTrigger className="w-[150px]">
                <ListFilter className="size-4" />
                <SelectValue placeholder="What" />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">Everything</SelectItem>
                <SelectItem value="run">Runs only</SelectItem>
                <SelectItem value="decision">Decisions only</SelectItem>
              </SelectContent>
            </Select>

            <ExportButton entries={shown} name={view.slug} viewerId={viewerId} />
          </div>
        </header>

        {shown.length === 0 ? (
          <p className="px-4 pb-4 text-sm text-on-surface-variant">
            {entries.length === 0
              ? "Nothing has happened here yet."
              : "Nothing matches those filters."}
          </p>
        ) : (
          <ActivityTable entries={shown} viewerId={viewerId} />
        )}
      </section>
    </main>
  )
}

/**
 * The filtered table as a CSV, built in the browser from what is on screen.
 *
 * A blob rather than an endpoint: the rows are already here, so a download
 * endpoint would re-query and re-authorise to produce bytes the page is
 * holding. What you exported is exactly what you were looking at, which is the
 * property that makes an export trustworthy.
 */
function ExportButton({
  entries,
  name,
  viewerId,
}: {
  entries: ActivityEntry[]
  name: string
  viewerId: string | null
}) {
  const download = () => {
    const header = ["Created at", "Created by", "Activity", "Section", "Status"]
    const rows = entries.map((entry) => [
      formatDateTime(entry.at),
      who(entry, viewerId),
      entry.summary,
      entry.section_name ?? "This app",
      entry.kind === "decision" ? "" : OUTCOME[entry.state ?? "ok"],
    ])
    const csv = [header, ...rows].map((row) => row.map(cell).join(",")).join("\r\n")
    // ﻿ so Excel opens it as UTF-8 — without it ₹ and Indian names arrive
    // mangled, which is most of what these files contain.
    const blob = new Blob(["﻿", csv], { type: "text/csv;charset=utf-8" })
    const url = URL.createObjectURL(blob)
    const link = document.createElement("a")
    link.href = url
    link.download = `${name}-activity.csv`
    link.click()
    URL.revokeObjectURL(url)
  }

  return (
    <Button variant="outline" size="sm" onClick={download} disabled={entries.length === 0}>
      <Download />
      Export CSV
    </Button>
  )
}

const OUTCOME: Record<string, string> = {
  ok: "Done",
  attention: "Didn't finish",
  pending: "In progress",
}

/** Quote a cell only when it needs it, and double any quote inside — a name
 *  with a comma in it is the ordinary case, not the edge one. */
function cell(value: string): string {
  return /[",\r\n]/.test(value) ? `"${value.replace(/"/g, '""')}"` : value
}

/** The same words the table shows, so an export matches what was on screen. */
function who(entry: ActivityEntry, viewerId: string | null): string {
  if (!entry.actor_user_id) return entry.actor_label ?? "This app"
  return entry.actor_user_id === viewerId ? "You" : "A teammate"
}
