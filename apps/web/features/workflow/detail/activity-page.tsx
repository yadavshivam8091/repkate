"use client"

/**
 * Workflow activity — everything that has happened TO this workflow.
 *
 * Two lanes in ONE timeline: runs (started / finished / failed) and changes
 * (published, paused, renamed). They interleave chronologically on purpose —
 * "it broke at 09:02" and "someone published at 08:41" only mean something
 * next to each other, and splitting them into separate screens is what makes
 * that connection invisible.
 *
 * The change lane reads `GET /workflows/{id}/events`, which exists and is
 * wired but is NOT yet written to by anything (workflow_activity_event is
 * empty). It therefore renders an honest "nothing recorded" state rather than
 * being hidden, so the gap is visible instead of runs silently posing as the
 * whole story.
 */

import { useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  CheckCircle2,
  Clock3,
  Pause,
  PencilLine,
  Play,
  Search,
  XCircle,
} from "lucide-react"

import { ActivityTimeline, type TimelineEntry } from "@/components/ui/activity-timeline"
import { PageError, PageLoading } from "@/components/ui/async-states"
import { Input } from "@/components/ui/input"
import { formatTriggerSource } from "@/lib/format"
import { listWorkflowEvents, type WorkflowEvent } from "@/lib/api/workflows"
import type { WorkflowRunListItem } from "@/lib/api/runs"
import { useWorkflow, useWorkflowRuns } from "@/lib/hooks/queries"
import { cn } from "@/lib/utils"
import { RunStrip } from "@/components/ui/run-strip"
import { SearchField } from "@/components/ui/search-field"

type Lane = "all" | "runs" | "changes"

/** One row of the merged timeline, whichever lane it came from. */
type Entry = TimelineEntry & { lane: Exclude<Lane, "all"> }

const CHANGE_META: Record<string, { icon: typeof PencilLine; title: string }> = {
  workflow_published: { icon: PencilLine, title: "Published" },
  workflow_paused: { icon: Pause, title: "Paused" },
  workflow_resumed: { icon: Play, title: "Resumed" },
  workflow_renamed: { icon: PencilLine, title: "Renamed" },
}

function runEntries(runs: WorkflowRunListItem[]): Entry[] {
  return runs.flatMap((run) => {
    const rows: Entry[] = []
    const durationMs =
      run.started_at && run.ended_at
        ? new Date(run.ended_at).getTime() - new Date(run.started_at).getTime()
        : null
    const duration = durationMs === null ? null : `${Math.max(1, Math.round(durationMs / 1000))}s`

    if (run.ended_at) {
      const failed = run.status === "failed" || run.status === "cancelled"
      rows.push({
        id: `${run.id}:end`,
        at: run.ended_at,
        icon: failed ? XCircle : CheckCircle2,
        tone: failed
          ? "text-rose-600 dark:text-rose-400"
          : "text-emerald-600 dark:text-emerald-400",
        title: failed ? "Run failed" : "Run completed",
        detail: [duration, formatTriggerSource(run.trigger_source)].filter(Boolean).join(" · ") || null,
        meta: null,
        href: `/runs/${run.id}`,
        lane: "runs",
      })
    }
    // The START is a separate row, not a subtitle: a run that started and never
    // finished is exactly the case you are hunting for, and it has no end row.
    rows.push({
      id: `${run.id}:start`,
      at: run.started_at ?? run.created_at,
      icon: run.ended_at ? Play : Clock3,
      tone: run.ended_at ? "text-on-surface-variant" : "text-blue-600 dark:text-blue-400",
      title: run.ended_at ? "Run started" : "Run in progress",
      detail: formatTriggerSource(run.trigger_source),
      meta: null,
      href: `/runs/${run.id}`,
      lane: "runs",
    })
    return rows
  })
}

function changeEntries(events: WorkflowEvent[]): Entry[] {
  return events.flatMap((event) => {
    const meta = CHANGE_META[event.event_type]
    // Unknown types are SKIPPED rather than shown raw: the same log carries
    // low-level run telemetry, and dumping `step.started` rows here would bury
    // the handful of changes a person actually made.
    if (!meta) return []
    return [
      {
        id: event.event_id,
        at: event.timestamp,
        icon: meta.icon,
        tone: "text-on-surface-variant",
        title: meta.title,
        detail: event.message ?? null,
        meta: event.actor_user_id ?? null,
        href: null,
        lane: "changes" as const,
      },
    ]
  })
}

export function WorkflowActivityView({ workflowId }: { workflowId: string }) {
  const [lane, setLane] = useState<Lane>("all")
  const [query, setQuery] = useState("")

  const workflowQuery = useWorkflow(workflowId)
  const runsQuery = useWorkflowRuns(workflowId, { limit: 100 })
  const eventsQuery = useQuery({
    queryKey: ["workflow-events", workflowId],
    queryFn: () => listWorkflowEvents(workflowId, { limit: 200 }),
  })

  const runs = useMemo<WorkflowRunListItem[]>(
    () => (runsQuery.isError ? [] : (runsQuery.data?.items ?? [])),
    [runsQuery.isError, runsQuery.data],
  )

  const entries = useMemo(() => {
    const events = eventsQuery.isError ? [] : (eventsQuery.data?.items ?? [])
    return [...runEntries(runs), ...changeEntries(events)]
      .filter((entry) => Boolean(entry.at))
      .sort((a, b) => b.at.localeCompare(a.at))
  }, [runs, eventsQuery.data, eventsQuery.isError])

  const counts = {
    all: entries.length,
    runs: entries.filter((entry) => entry.lane === "runs").length,
    changes: entries.filter((entry) => entry.lane === "changes").length,
  }

  const shown = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return entries.filter(
      (entry) =>
        (lane === "all" || entry.lane === lane) &&
        (needle === "" ||
          entry.title.toLowerCase().includes(needle) ||
          (entry.detail ?? "").toLowerCase().includes(needle) ||
          (entry.meta ?? "").toLowerCase().includes(needle)),
    )
  }, [entries, lane, query])

  if (workflowQuery.isLoading) return <PageLoading />
  if (workflowQuery.isError || !workflowQuery.data) {
    return (
      <PageError
        message="Could not load this workflow."
        backHref="/workflows"
        backLabel="Back to workflows"
      />
    )
  }
  const workflow = workflowQuery.data

  return (
    <div className="flex w-full flex-col gap-4 px-4 py-5 md:px-8">
      <div>
        <h1 className="truncate text-title-lg text-on-surface">{workflow.name} · Activity</h1>
        <p className="mt-1 text-body-sm text-on-surface-variant">
          Everything that has happened to this workflow.
        </p>
      </div>

      <section className="card-raised overflow-hidden rounded-xl border border-outline-variant bg-card">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-outline-variant/70 px-3 pt-2">
          <div className="flex flex-wrap items-center gap-4">
            {(["all", "runs", "changes"] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setLane(key)}
                className={cn(
                  "-mb-px flex items-center gap-1.5 border-b-2 pb-2 pt-1 text-xs font-medium capitalize transition-colors",
                  lane === key
                    ? "border-primary text-on-surface"
                    : "border-transparent text-on-surface-variant hover:text-on-surface",
                )}
              >
                {key}
                <span
                  className={cn(
                    "rounded-full px-1.5 py-px text-[11px] tabular-nums",
                    lane === key
                      ? "bg-primary/12 text-primary"
                      : "bg-surface-container text-on-surface-variant",
                  )}
                >
                  {counts[key]}
                </span>
              </button>
            ))}
          </div>

          <SearchField
            value={query}
            onChange={setQuery}
            placeholder="Search activity…"
            className="mb-2 w-56"
            inputClassName="h-8 bg-card"
          />
        </div>

        {/* Same strip as the detail rail — the whole-history shape, before the
            day-by-day rows. */}
        {runs.length > 0 ? (
          <div className="border-b border-outline-variant/50 px-4 py-3">
            <RunStrip runs={runs} limit={30} />
          </div>
        ) : null}

        {runsQuery.isLoading ? (
          <p className="px-4 py-10 text-center text-sm text-on-surface-variant">Loading activity…</p>
        ) : shown.length === 0 ? (
          <p className="px-4 py-10 text-center text-sm text-on-surface-variant">
            {lane === "changes"
              ? "No changes recorded yet — edits and publishes will appear here."
              : "Nothing here yet."}
          </p>
        ) : (
          <ActivityTimeline entries={shown} />
        )}
      </section>
    </div>
  )
}
