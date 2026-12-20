"use client"

import { useState } from "react"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import { CirclePlay } from "lucide-react"

import { EmptyState, PageError } from "@/components/ui/async-states"
import { PageHeading } from "@/components/ui/page-heading"
import { RunStrip } from "@/components/ui/run-strip"
import { SkeletonCard } from "@/components/ui/skeleton-card"
import { Skeleton } from "@/components/ui/skeleton"
import { KpiCard } from "@/features/dashboard/kpi-card"
import { EmptyOnboarding } from "@/features/workflow/empty"
import { useWorkflows } from "@/lib/hooks/queries"
import { RunTimeline } from "@/features/runs/list/run-timeline"
import { useInfiniteScrollSentinel } from "@/features/runs/list/use-infinite-scroll-sentinel"
import { useRunsFeed } from "@/features/runs/list/use-runs-feed"
import { useRunStats } from "@/features/runs/list/use-run-stats"
import { ActiveWorkflowFilterChip, WorkflowPicker, type WorkflowPickerValue } from "@/features/runs/list/workflow-picker"

export function RunsFeedView() {
  const router = useRouter()
  const pathname = usePathname()
  const searchParams = useSearchParams()

  const workflowId = searchParams.get("workflow_id")
  const workflowNameParam = searchParams.get("workflow_name")

  const { data: workflowsData } = useWorkflows({ limit: 100 })
  const resolvedWorkflowName =
    workflowNameParam ?? workflowsData?.items.find((wf) => wf.id === workflowId)?.name ?? null

  /** The one run both the strip and the feed are pointing at. Lifted here
   *  because they are siblings over the SAME array — no lookup, no fetch, and
   *  whichever one the pointer is on, both mark it. */
  const [hoveredRunId, setHoveredRunId] = useState<string | null>(null)
  const statsQuery = useRunStats()
  const { runs, isLoading, isError, refetch, fetchNextPage, hasNextPage, isFetchingNextPage, isFetchNextPageError } =
    useRunsFeed(workflowId)

  const sentinelRef = useInfiniteScrollSentinel({
    onLoadMore: () => {
      if (hasNextPage && !isFetchingNextPage) fetchNextPage()
    },
    canLoadMore: !!hasNextPage && !isFetchingNextPage && !isFetchNextPageError,
  })

  function applyWorkflowFilter(workflow: WorkflowPickerValue | null) {
    const params = new URLSearchParams(searchParams.toString())
    if (workflow) {
      params.set("workflow_id", workflow.id)
      params.set("workflow_name", workflow.name)
    } else {
      params.delete("workflow_id")
      params.delete("workflow_name")
    }
    const qs = params.toString()
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false })
  }

  const noRunsAtAll = !isLoading && !isError && runs.length === 0 && !workflowId

  return (
    <div className="flex w-full flex-col gap-5 px-6 py-8 md:px-10">
      {/* ── Header — title left, the dashboard's KPI cards right ── */}
      <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-start">
        <PageHeading
          title="Runs"
          description="Live and historical executions across your workflows."
        />
        <div className="grid w-full grid-cols-3 gap-3 lg:w-auto lg:min-w-[480px] lg:max-w-[560px]">
          {statsQuery.data ? (
            <>
              <KpiCard
                label="Total Runs"
                stat={{ id: "runs", tone: "brand", value: String(statsQuery.data.total_runs) }}
              />
              <KpiCard
                label="Needs Attention"
                stat={{ id: "action", tone: "error", value: String(statsQuery.data.failed) }}
              />
              <KpiCard
                label="Success Rate"
                stat={{
                  id: "success",
                  tone: "success",
                  value: `${Math.round(statsQuery.data.success_rate)}%`,
                }}
              />
            </>
          ) : (
            Array.from({ length: 3 }).map((_, i) => <SkeletonCard key={i} variant="stat" />)
          )}
        </div>
      </div>

      {/* Outcome-at-a-glance for the loaded window — green/red per run. It
          PINS to the top of the scroll area: the shape of the last 30 runs is
          the one thing worth keeping on screen while you scroll the feed.
          Negative margins so the pinned bar's background spans the page
          gutters instead of leaving a transparent strip either side. */}
      {runs.length > 0 ? (
        <div className="sticky top-0 z-20 -mx-6 border-b border-outline-variant/60 bg-background/95 px-6 py-2 backdrop-blur md:-mx-10 md:px-10">
          <RunStrip
            runs={runs}
            limit={30}
            hoveredRunId={hoveredRunId}
            onHoverRun={setHoveredRunId}
          />
        </div>
      ) : null}

      {/* ── Toolbar ── */}
      <div className="flex flex-wrap items-center gap-2">
        <WorkflowPicker
          value={workflowId ? { id: workflowId, name: resolvedWorkflowName ?? "Filtered workflow" } : null}
          onSelect={applyWorkflowFilter}
        />
        {workflowId ? (
          <ActiveWorkflowFilterChip
            name={resolvedWorkflowName ?? "Filtered workflow"}
            onClear={() => applyWorkflowFilter(null)}
          />
        ) : null}
      </div>

      <div className="h-px w-full bg-outline-variant/60" />

      {/* ── Feed ── */}
      {noRunsAtAll ? (
        <EmptyOnboarding variant="run" />
      ) : isLoading ? (
        <div className="flex flex-col gap-2">
          {Array.from({ length: 6 }).map((_, i) => (
            <Skeleton key={i} className="h-16 rounded-xl" />
          ))}
        </div>
      ) : isError ? (
        <PageError message="Could not load runs." onRetry={() => void refetch()} className="min-h-40" />
      ) : runs.length === 0 ? (
        <EmptyState
          icon={CirclePlay}
          title="No runs for this workflow yet"
          hint="Trigger a run, or clear the filter to see all runs."
          className="min-h-40"
        />
      ) : (
        <RunTimeline
          runs={runs}
          workflowNameKnown={!workflowId}
          sentinelRef={sentinelRef}
          hasNextPage={!!hasNextPage}
          isFetchingNextPage={isFetchingNextPage}
          isFetchNextPageError={isFetchNextPageError}
          onRetryNextPage={() => void fetchNextPage()}
          hoveredRunId={hoveredRunId}
          onHoverRun={setHoveredRunId}
        />
      )}
    </div>
  )
}
