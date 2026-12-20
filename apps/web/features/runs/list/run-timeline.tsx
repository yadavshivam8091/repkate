"use client"

import { Fragment, useMemo, useState, type RefObject } from "react"
import { useRouter } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { toast } from "sonner"
import { AlertTriangle, ArrowRight, Check, Clock, Loader2, RotateCw } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Card } from "@/components/ui/card"
import { StatusChip } from "@/components/ui/status-chip"
import { APP_LOCALE, formatDateTime, formatDuration, formatTriggerSource, shortId } from "@/lib/format"
import { workflowTypeFromName, workflowTypeMeta } from "@/lib/icon-registry"
import { RUN_STATUS_META, statusMeta } from "@/lib/status"
import { getRun, listRunSteps, type RunStep, type WorkflowRunListItem } from "@/lib/api/runs"
import { triggerRun } from "@/lib/api/workflows"
import { cn } from "@/lib/utils"

/** "Today" / "Yesterday" / "15 July 2026" — calendar-day bucket for the
 *  timeline's date-group labels (local to this view; no other screen groups
 *  by day, and this is the one place that wants the full month + year). */
function dayBucketLabel(iso: string): string {
  const date = new Date(iso)
  const now = new Date()
  const startOfDay = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
  const diffDays = Math.round((startOfDay(now) - startOfDay(date)) / 86_400_000)
  if (diffDays === 0) return "Today"
  if (diffDays === 1) return "Yesterday"
  return date.toLocaleDateString(APP_LOCALE, { day: "numeric", month: "long", year: "numeric" })
}

type DayGroup = { label: string; runs: WorkflowRunListItem[] }

/** Status dot on the rail — colour/icon encodes severity so the feed reads at
 *  a glance: pulsing primary for live, red ring for failure, amber for
 *  needs-your-input, plain neutral dot otherwise. */
function TimelineDot({ status }: { status: WorkflowRunListItem["status"] }) {
  if (status === "running") {
    return (
      <span className="relative flex size-7 items-center justify-center">
        <span className="absolute size-full animate-ping rounded-full bg-primary/30" />
        <span className="relative flex size-6 items-center justify-center rounded-full bg-primary text-primary-foreground">
          <Loader2 className="size-3.5 animate-spin" />
        </span>
      </span>
    )
  }
  if (status === "failed" || status === "cancelled") {
    return (
      <span className="flex size-7 items-center justify-center rounded-full border-2 border-red-500 bg-red-50 text-red-500 dark:bg-red-950/40">
        <AlertTriangle className="size-3.5" />
      </span>
    )
  }
  if (status === "waiting_approval") {
    return (
      <span className="flex size-7 items-center justify-center rounded-full border-2 border-amber-400 bg-amber-50 text-amber-600 dark:bg-amber-950/30">
        <Clock className="size-3.5" />
      </span>
    )
  }
  if (status === "completed") {
    return (
      <span className="flex size-7 items-center justify-center rounded-full border-2 border-emerald-500 bg-emerald-50 text-emerald-600 dark:bg-emerald-950/30">
        <Check className="size-3.5" />
      </span>
    )
  }
  const dot = status === "skipped" ? "bg-slate-300" : "bg-slate-400"
  return <span className={cn("size-2.5 rounded-full", dot)} />
}


/** The one shared read of a run's detail + step scoreboard. The card's step
 *  progress and its expanded scoreboard use the same key, so a run is fetched
 *  once and the expansion opens instantly.
 *
 *  The step scoreboard is not on the feed payload, so this is a request per
 *  run. A FINISHED run's steps never change again — cached for the session,
 *  fetched once. Only a live run re-polls. */
function useRunDetail(runId: string, { live }: { live: boolean }) {
  return useQuery({
    queryKey: ["run-detail", runId],
    queryFn: async () => {
      const detail = await getRun(runId)
      return { detail, steps: await listRunSteps(detail.links.steps) }
    },
    staleTime: live ? 5_000 : Infinity,
    refetchInterval: live ? 5_000 : false,
  })
}

/** Which step the run is on — in every state, which is the point: a failed run
 *  should say WHICH step failed, a finished one that it got through them all.
 *  A failed step wins over a running one (a retry can leave both), then the
 *  running step, then however many are done. */
function stepProgress(
  steps: RunStep[],
): { current: number; total: number; label: string | null; failed: boolean } | null {
  if (steps.length === 0) return null
  const failedIndex = steps.findIndex((step) => step.status === "failed")
  const runningIndex = steps.findIndex((step) => step.status === "running")
  const done = steps.filter((step) => step.status === "completed" || step.status === "skipped").length
  const index =
    failedIndex >= 0 ? failedIndex : runningIndex >= 0 ? runningIndex : Math.min(done, steps.length - 1)
  return {
    current: index + 1,
    total: steps.length,
    label: steps[index]?.step_label ?? null,
    failed: failedIndex >= 0,
  }
}

export function RunTimeline({
  runs,
  workflowNameKnown,
  sentinelRef,
  hasNextPage,
  isFetchingNextPage,
  isFetchNextPageError,
  onRetryNextPage,
  hoveredRunId = null,
  onHoverRun,
}: {
  runs: WorkflowRunListItem[]
  /** False when the rows came from the workflow-scoped endpoint, whose
   *  response has no `workflow_name` join (it is redundant there). */
  workflowNameKnown: boolean
  sentinelRef: RefObject<HTMLDivElement | null>
  hasNextPage: boolean
  isFetchingNextPage: boolean
  isFetchNextPageError: boolean
  onRetryNextPage: () => void
  /** Shared with the strip above: whichever of the two you point at, both
   *  mark the same run. */
  hoveredRunId?: string | null
  onHoverRun?: (runId: string | null) => void
}) {
  const groups = useMemo<DayGroup[]>(() => {
    const out: DayGroup[] = []
    for (const run of runs) {
      const label = dayBucketLabel(run.started_at ?? run.created_at)
      const current = out[out.length - 1]
      if (current && current.label === label) {
        current.runs.push(run)
      } else {
        out.push({ label, runs: [run] })
      }
    }
    return out
  }, [runs])

  return (
    <div className="py-3 pl-2 pr-4">
      <div className="grid grid-cols-[100px_28px_1fr] gap-x-6">
        {groups.map((group, gi) => (
          <Fragment key={`${group.label}-${gi}`}>
            {/* date-label cell — the OUTER box spans this group's full row
                range (so it is the containing block the sticky label is pinned
                within); the INNER box is the sticky element. It sits flush at
                the top of the group — the gap between groups lives BELOW it,
                as extra top padding on the group's first run row. */}
            <div style={{ gridRow: `span ${group.runs.length}` }} className="relative">
              <div className="sticky top-[76px] flex flex-col gap-1.5 pb-2 pt-3.5 text-left text-xs font-semibold text-on-surface-variant">
                <span className="whitespace-nowrap">{group.label}</span>
                <span className="h-px w-full bg-outline-variant" />
              </div>
            </div>

            {group.runs.map((run, ri) => {
              const isFirstOverall = gi === 0 && ri === 0
              const isLastOverall = gi === groups.length - 1 && ri === group.runs.length - 1
              const topGap = gi > 0 && ri === 0 ? "pt-8" : ""
              return (
                <Fragment key={run.id}>
                  {/* dot + rail cell — ONE continuous line spanning this
                      (possibly taller, due to topGap or an open card) row's
                      full height, with the dot on top wherever it lands.
                      Robust to row-height changes, unlike fixed segments. */}
                  <div className={cn("relative flex justify-center", topGap)}>
                    {isFirstOverall ? (
                      <div
                        className="absolute left-1/2 w-px -translate-x-1/2 bg-outline-variant"
                        style={{ top: "0.75rem", bottom: 0 }}
                      />
                    ) : isLastOverall ? (
                      <div
                        className="absolute left-1/2 top-0 w-px -translate-x-1/2 bg-outline-variant"
                        style={{ height: "0.75rem" }}
                      />
                    ) : (
                      <div className="absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-outline-variant" />
                    )}
                    <div className="z-10 mt-3">
                      <TimelineDot status={run.status} />
                    </div>
                  </div>

                  {/* card cell */}
                  <div className={cn("min-w-0 pb-3", topGap)}>
                    <RunCard
                    run={run}
                    workflowNameKnown={workflowNameKnown}
                    marked={run.id === hoveredRunId}
                    onHover={onHoverRun}
                  />
                  </div>
                </Fragment>
              )
            })}
          </Fragment>
        ))}
      </div>

      {isFetchNextPageError ? (
        <button
          type="button"
          onClick={onRetryNextPage}
          className="ml-[152px] rounded-xl border border-outline-variant px-4 py-3 text-center text-xs font-medium text-on-surface-variant hover:bg-surface-container-low"
        >
          Couldn&apos;t load more — retry
        </button>
      ) : hasNextPage ? (
        <div ref={sentinelRef} className="h-1" />
      ) : null}

      {isFetchingNextPage ? (
        <div className="ml-[152px] flex items-center gap-2 py-3 text-xs text-on-surface-variant">
          <Loader2 className="size-3.5 animate-spin" />
          Loading more…
        </div>
      ) : null}
    </div>
  )
}

/** One run on the timeline. Clicking it opens the run page — that page is the
 *  detail view, so the feed does not carry a second copy of it. */
function RunCard({
  run,
  workflowNameKnown,
  marked = false,
  onHover,
}: {
  run: WorkflowRunListItem
  workflowNameKnown: boolean
  /** True while the strip above is pointing at this run. */
  marked?: boolean
  onHover?: (runId: string | null) => void
}) {
  const router = useRouter()
  const [retrying, setRetrying] = useState(false)
  const meta = workflowTypeMeta(workflowTypeFromName(run.workflow_name))
  const Icon = meta.icon
  const title = run.workflow_name ?? (workflowNameKnown ? "Workflow" : `Run ${shortId(run.id)}`)
  const chip = statusMeta(RUN_STATUS_META, run.status, "queued")
  const needsAttention = run.status === "failed" || run.status === "cancelled"
  const live = run.status === "running" || run.status === "waiting_approval"
  const href = `/runs/${run.id}`

  const { data } = useRunDetail(run.id, { live })
  const progress = data ? stepProgress(data.steps) : null

  const line = [
    formatDateTime(run.started_at ?? run.created_at),
    formatDuration(run.started_at, run.ended_at),
    formatTriggerSource(run.trigger_source),
    `#${shortId(run.id, 6)}`,
  ]
    .filter(Boolean)
    .join(" · ")

  async function handleRetry() {
    if (retrying) return
    setRetrying(true)
    try {
      await triggerRun(run.workflow_id)
      toast.success(`Run queued for "${title}"`)
    } catch {
      toast.error("Failed to queue run. Please try again.")
    } finally {
      setRetrying(false)
    }
  }

  return (
    <Card
      role="link"
      tabIndex={0}
      aria-label={`Open ${title}`}
      onClick={() => router.push(href)}
      onKeyDown={(event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          router.push(href)
        }
      }}
      // Pointing at this card raises its tick in the strip above. Focus does
      // the same, so keyboard users get the position cue too.
      onMouseEnter={() => onHover?.(run.id)}
      onMouseLeave={() => onHover?.(null)}
      onFocus={() => onHover?.(run.id)}
      onBlur={() => onHover?.(null)}
      className={cn(
        "cursor-pointer gap-0 overflow-hidden py-0 transition-all hover:bg-muted hover:shadow-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/50",
        // Marked from the OTHER direction — the pointer is on the tick, not
        // here — so this card has to show it itself. Accent border, the same
        // mark the list cards use.
        marked && "border-primary bg-muted",
      )}
    >
      <div className="flex w-full items-center gap-3 px-3 py-2.5">
        <div className={`flex size-8 shrink-0 items-center justify-center rounded-lg ${meta.tile}`}>
          <Icon className="size-4" />
        </div>

        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate text-sm font-semibold text-on-surface">{title}</span>
            <StatusChip meta={chip} size="xs" />
          </div>
          <p className="mt-0.5 truncate text-xs text-on-surface-variant">
            {line}
            {progress?.label ? <span className="ml-2">{progress.label}</span> : null}
          </p>
        </div>

        {progress ? (
          <div className="hidden shrink-0 items-center gap-2 sm:flex">
            <span className="h-1 w-16 overflow-hidden rounded-full bg-surface-container-highest">
              <span
                className={cn(
                  "block h-full rounded-full transition-[width]",
                  progress.failed ? "bg-red-500" : "bg-primary",
                )}
                style={{ width: `${Math.round((progress.current / progress.total) * 100)}%` }}
              />
            </span>
            <span
              className={cn(
                "text-xs tabular-nums",
                progress.failed ? "text-red-500" : "text-on-surface-variant",
              )}
            >
              {progress.failed ? "Failed at step" : "Step"} {progress.current} of {progress.total}
            </span>
          </div>
        ) : null}

        {needsAttention ? (
          <Button
 size="sm"
            className="h-7 shrink-0 gap-1 px-2.5 text-xs"
            disabled={retrying}
            onClick={(event) => {
              event.stopPropagation()
              void handleRetry()
            }}
          >
            <RotateCw className={cn("size-3", retrying && "animate-spin")} />
            {retrying ? "Queuing" : "Retry Now"}
          </Button>
        ) : null}

        <ArrowRight className="size-4 shrink-0 text-on-surface-variant/50" />
      </div>
    </Card>
  )
}
