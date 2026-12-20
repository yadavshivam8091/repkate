import { AlertTriangle, CheckCircle2, Hand, Loader2, Workflow } from "lucide-react"

import type { ActivityEntry } from "@/workflow-app/server/api"
import { formatDateTime } from "@/lib/format"
import { rowTone } from "@/lib/row-tone"
import { cn } from "@/lib/utils"

/**
 * The app's history as a TABLE: when, who, what, how it went.
 *
 * A feed was the wrong shape. Four facts per line, the same four every time,
 * is a table — and a reader scanning "who did this?" down a column does it in
 * one pass, where a feed makes them read every line. It is also the shape the
 * rest of RepKate uses for exactly this, so every measurement below is copied
 * from `features/dashboard/automations-table.tsx`: `ui-label` head row on
 * `bg-surface-container/50`, `px-4/px-3 py-2` heads, `py-2.5` cells,
 * hairline row borders, tinted identity tile per row.
 *
 * One component, two callers — the Activity page and each section page — so
 * per-section and app-wide history can never be laid out differently.
 */
export function ActivityTable({
  entries,
  viewerId,
  /** Whether to carry a WHERE column. False on a section's own page, where
   *  every row is that section. */
  showWhere = true,
}: {
  entries: ActivityEntry[]
  viewerId?: string | null
  showWhere?: boolean
}) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="ui-label border-y border-outline-variant/70 bg-surface-container/50">
            {/* Named the way a record IS named, not by the question each column
                answers. "When / Who / What happened / Where" read like an
                interrogation; these are the words already on every other table
                in the product. */}
            <th className="px-4 py-2 text-left font-medium whitespace-nowrap">
              Created at
            </th>
            <th className="px-3 py-2 text-left font-medium">Created by</th>
            <th className="px-3 py-2 text-left font-medium">Activity</th>
            {showWhere ? (
              <th className="px-3 py-2 text-left font-medium">Section</th>
            ) : null}
            <th className="px-4 py-2 text-left font-medium">Status</th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry) => (
            <Row key={entry.id} entry={entry} viewerId={viewerId} showWhere={showWhere} />
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Row({
  entry,
  viewerId,
  showWhere,
}: {
  entry: ActivityEntry
  viewerId?: string | null
  showWhere: boolean
}) {
  return (
    <tr className="border-b border-outline-variant/50 last:border-b-0 hover:bg-surface-container/40">
      <td className="px-4 py-2.5 whitespace-nowrap text-on-surface-variant tabular-nums">
        {formatDateTime(entry.at)}
      </td>
      <td className="px-3 py-2.5 whitespace-nowrap">
        <Who entry={entry} viewerId={viewerId} />
      </td>
      <td className="px-3 py-2.5">
        <span className="block">{what(entry)}</span>
        {/* The milestone trail, inline and quiet — the detail behind the
            sentence, for the rows where a reader wants it. */}
        {entry.steps.length > 1 ? (
          <span className="mt-0.5 flex flex-wrap gap-x-2 text-xs text-on-surface-variant">
            {entry.steps.map((step) => (
              <span key={step.label} className="inline-flex items-center gap-1">
                {step.state === "failed" ? (
                  <AlertTriangle className="size-3 shrink-0 text-error" />
                ) : step.state === "done" ? (
                  <CheckCircle2 className="size-3 shrink-0" />
                ) : (
                  <span className="size-1 shrink-0 rounded-full bg-outline" />
                )}
                {step.label}
              </span>
            ))}
          </span>
        ) : null}
      </td>
      {showWhere ? (
        <td className="px-3 py-2.5 whitespace-nowrap text-on-surface-variant">
          {entry.section_name ?? "This app"}
        </td>
      ) : null}
      <td className="px-4 py-2.5 whitespace-nowrap">
        <Outcome entry={entry} />
      </td>
    </tr>
  )
}

/** Who acted: you, a teammate, a machine, or the app itself.
 *
 *  Names are deliberately absent from the response — the id comes down and the
 *  viewer's own id decides the word, so no screen resolves a name and no
 *  payload carries one. Same rule the apps list already follows. */
function Who({ entry, viewerId }: { entry: ActivityEntry; viewerId?: string | null }) {
  const isPerson = Boolean(entry.actor_user_id)
  const label = entry.actor_user_id
    ? entry.actor_user_id === viewerId
      ? "You"
      : "A teammate"
    : (entry.actor_label ?? "This app")
  const Icon = entry.kind === "decision" ? Hand : Workflow
  return (
    <span className="inline-flex items-center gap-2">
      <span
        className={cn(
          "grid size-6 shrink-0 place-items-center rounded-md",
          entry.actor_user_id
            ? rowTone(entry.actor_user_id)
            : "bg-surface-container-high text-on-surface-variant",
        )}
      >
        <Icon className="size-3" />
      </span>
      <span className={isPerson ? "font-medium" : "text-on-surface-variant"}>{label}</span>
    </span>
  )
}

/** The sentence, minus its section name.
 *
 *  Always stripped: with a Where column the row says it twice, and on a
 *  section's own page the heading already says it. Either way the section name
 *  in this cell is the same words a reader just read. */
function what(entry: ActivityEntry): string {
  if (!entry.section_name) return entry.summary
  const prefix = `${entry.section_name} · `
  if (entry.summary.startsWith(prefix)) return entry.summary.slice(prefix.length)
  // A run whose subject did not resolve has the bare section name as its whole
  // sentence, which would leave this cell empty — so it says what happened.
  return entry.summary === entry.section_name ? "Ran" : entry.summary
}

function Outcome({ entry }: { entry: ActivityEntry }) {
  if (entry.kind === "decision") {
    // A decision has no outcome beyond having been made. An em dash is the
    // honest cell; a green tick would claim something happened afterwards.
    return <span className="text-outline">—</span>
  }
  if (entry.state === "attention") {
    return (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-error">
        <AlertTriangle className="size-3.5 shrink-0" />
        Didn&apos;t finish
      </span>
    )
  }
  if (entry.state === "pending") {
    // `pending` covers queued, running, WAITING ON A PERSON and paused — the
    // spec's state is a closed set of three, so this one word has to be true
    // for all four. "Running" claimed a run parked on an approval was working.
    return (
      <span className="inline-flex items-center gap-1.5 text-xs font-medium text-on-surface-variant">
        <Loader2 className="size-3.5 shrink-0 animate-spin" />
        In progress
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1.5 text-xs font-medium text-success">
      <CheckCircle2 className="size-3.5 shrink-0" />
      Done
    </span>
  )
}
