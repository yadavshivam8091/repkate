"use client"

/**
 * WorkflowDetailView — the OBSERVE surface for one workflow.
 *
 * List → here (vitals, steps, outputs, recent activity). The single change
 * surface stays the builder (chat + graph): "Edit in builder" opens the same
 * build-session page used for creation — chat IS the editor, so there is
 * deliberately no second edit mode here.
 *
 * Three questions, in the order they get asked:
 *   1. Can it run?        → the readiness banner, shown ONLY when it cannot
 *   2. What does it do?   → Steps, joined to per-step connection readiness
 *   3. What has it done?  → Outputs (the files) and Activity (the last runs)
 *
 * `/runs?workflow_id=…` remains the real runs table; Activity here is a
 * five-row preview, not a second copy of it.
 */

import { useMemo, useState } from "react"
import Link from "next/link"
import { useQueries } from "@tanstack/react-query"
import {
  Activity,
  ArrowRight,
  BadgeCheck,
  CheckCircle2,
  Clock3,
  Download,
  FileText,
  Maximize2,
  Minimize2,
  MoreHorizontal,
  Play,
  PlugZap,
  TriangleAlert,
  XCircle,
  Zap,
} from "lucide-react"

import { PageError, PageLoading } from "@/components/ui/async-states"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { getRun, type WorkflowRunListItem } from "@/lib/api/runs"
import { formatDateTime, relativeTime } from "@/lib/format"
import { useWorkflow, useWorkflowReadiness, useWorkflowRuns } from "@/lib/hooks/queries"
import { statusMeta, WORKFLOW_BADGE_META } from "@/lib/status"
import { cn } from "@/lib/utils"
import { useWorkflowActions } from "@/features/workflow/use-workflow-actions"
import { FlowCanvas } from "@/features/workflow/build-session/graph/FlowCanvas"
import { summarizeSchedule } from "@/features/workflow/build-session/graph/schedule-summary"
import { RunStrip } from "@/components/ui/run-strip"
import { useWorkflowDocument } from "./use-workflow-document"

/** Outputs are per-RUN, so a workflow-level file list has to be assembled from
 *  several. Ten is enough to cover "last month's file" without turning a tab
 *  into a fan-out. The run LIST carries no outputs — only `getRun` does — so
 *  each costs a request, which is why this only runs when the tab is opened. */
const OUTPUT_RUN_DEPTH = 10

export function WorkflowDetailView({ workflowId }: { workflowId: string }) {
  // The canvas can take the full viewport for a large workflow rather than
  // the rail permanently costing 340px on a 30-node graph.
  const [expanded, setExpanded] = useState(false)

  const workflowQuery = useWorkflow(workflowId)
  const workflow = workflowQuery.data ?? null
  const actions = useWorkflowActions(workflowId, workflow?.name)

  // Secondary data is best-effort — the page renders without it.
  const readinessQuery = useWorkflowReadiness(workflowId)
  const runsQuery = useWorkflowRuns(workflowId, { limit: 25 })
  const readiness = readinessQuery.data ?? null
  const runs = useMemo<WorkflowRunListItem[]>(
    () => (runsQuery.isError ? [] : (runsQuery.data?.items ?? [])),
    [runsQuery.isError, runsQuery.data],
  )

  const documentQuery = useWorkflowDocument(
    workflowId,
    workflow?.active_version_id ?? workflow?.draft_version_id ?? null,
  )
  const document = documentQuery.data ?? null

  // Exactly what the builder passes its canvas, so a node looks the same in
  // both places — this is the SAME component, not a read-only copy of it.
  const connections = useMemo(() => readiness?.connections ?? [], [readiness?.connections])
  const setupRequirementRefs = useMemo(
    () =>
      new Set(
        connections
          .filter((connection) => connection.needs_connection)
          .flatMap((connection) => connection.requirement_refs),
      ),
    [connections],
  )
  const missingRequirements = useMemo(
    () => connections.filter((connection) => connection.status === "needs_connect"),
    [connections],
  )

  // Vitals derived from the runs already fetched. The detail endpoint carries
  // no aggregates (the LIST does), and deriving beats a second round-trip.
  const vitals = useMemo(() => {
    const terminal = runs.filter((run) =>
      ["completed", "failed", "cancelled"].includes(run.status),
    )
    const ok = terminal.filter((run) => run.status === "completed").length
    const last = runs[0]
    return {
      total: runs.length,
      success: terminal.length ? Math.round((ok / terminal.length) * 100) : null,
      lastRun: last?.ended_at ?? last?.started_at ?? last?.created_at ?? null,
      trigger: last?.trigger_source ?? null,
    }
  }, [runs])

  if (workflowQuery.isLoading) return <PageLoading />
  if (workflowQuery.isError || !workflow) {
    return (
      <PageError
        message="Could not load this workflow."
        backHref="/workflows"
        backLabel="Back to workflows"
      />
    )
  }

  const badge = statusMeta(WORKFLOW_BADGE_META, workflow.badge ?? "draft", "draft")
  const draft = workflow.badge === "draft"
  const paused = workflow.badge === "paused" || workflow.badge === "archived"
  const blocked = readiness !== null && !readiness.ready

  return (
    <div className="flex w-full flex-col gap-4 px-4 py-5 md:px-8">
      {actions.dialog}

      {/* Name + actions. Navigation is the frame's job — the TopNav renders the
          back arrow and the trail, so this page renders neither. */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <h1 className="truncate text-title-lg text-on-surface">{workflow.name}</h1>
          <span
            className={cn(
              "shrink-0 rounded-md border px-2 py-0.5 text-xs font-medium",
              badge.chip,
            )}
          >
            {badge.label}
          </span>
        </div>

        <div className="flex items-center gap-1">
          <Button
 variant="outline"
            size="sm"
            className="h-8"
            onClick={actions.runNow}
            disabled={draft || actions.busy}>
            <Play />
            Run
          </Button>
          <Button onClick={actions.edit}>
            Edit in builder
          </Button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
 variant="ghost"
                size="icon"
                className="size-8 text-on-surface-variant"
                aria-label="More actions">
                <MoreHorizontal />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-44">
              {!draft ? (
                <DropdownMenuItem
                  onSelect={(event) => {
                    event.preventDefault()
                    void (paused ? actions.resume() : actions.pause())
                  }}
                >
                  {paused ? "Resume" : "Pause"}
                </DropdownMenuItem>
              ) : null}
              <DropdownMenuItem asChild>
                <Link href={actions.runsHref}>View all runs</Link>
              </DropdownMenuItem>
              <DropdownMenuSeparator />
              <DropdownMenuItem
                variant="destructive"
                onSelect={(event) => {
                  event.preventDefault()
                  void actions.archive(workflow.name)
                }}
              >
                Archive
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {/* Promoted out of a tab: a workflow that cannot run is the most
          important fact on the page, and it should not need a click. */}
      {blocked ? <BlockedBanner readiness={readiness} /> : null}

      <VitalsCards vitals={vitals} />

      {/* Canvas is the SUBJECT; activity and outputs are its context. Tabs made
          you click to find out whether the thing ran today — and a numbered
          step list could not represent a branch at all, which is most of why
          this stopped being a table. */}
      <div className="grid min-h-0 gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <section className="card-raised flex min-h-0 flex-col overflow-hidden rounded-xl border border-outline-variant bg-card">
          <header className="flex items-center justify-between gap-3 border-b border-outline-variant/70 bg-surface-container/50 px-3 py-2">
            <span className="ui-label">Flow</span>
            <Button
 variant="ghost"
              size="sm"
              className="h-7 text-xs text-on-surface-variant"
              onClick={() => setExpanded((open) => !open)}
            >
              {expanded ? <Minimize2 /> : <Maximize2 />}
              {expanded ? "Collapse" : "Expand"}
            </Button>
          </header>

          {/* FIXED height, not content-driven: a 30-node workflow would
              otherwise push Activity off the screen entirely. The canvas has
              its own zoom/fit controls for the rest. */}
          <div className={cn("min-h-0", expanded ? "h-[70vh]" : "h-[460px]")}>
            {documentQuery.isLoading ? (
              <p className="p-10 text-center text-sm text-on-surface-variant">Loading flow…</p>
            ) : document ? (
              <FlowCanvas
                workflow={document}
                setupRequirementRefs={setupRequirementRefs}
                missingRequirements={missingRequirements}
                scheduleSummary={summarizeSchedule(document.scheduler)}
              />
            ) : (
              <p className="p-10 text-center text-sm text-on-surface-variant">
                No flow yet — open the builder to add steps.
              </p>
            )}
          </div>
        </section>

        <div className="flex min-w-0 flex-col gap-4">
          <RailPanel title="Activity" href={`/workflows/${workflowId}/activity`}>
            <ActivityPanel runs={runs} />
          </RailPanel>
          <RailPanel title="Outputs" href={`/workflows/${workflowId}/outputs`}>
            <OutputsPanel runs={runs} />
          </RailPanel>
        </div>
      </div>
    </div>
  )
}

/** A rail card: title, a link to the real page, and its rows. The link matters
 *  — these are previews, and every one has a proper destination. */
function RailPanel({
  title,
  href,
  children,
}: {
  title: string
  href: string
  children: React.ReactNode
}) {
  return (
    <section className="card-raised overflow-hidden rounded-xl border border-outline-variant bg-card">
      <header className="flex items-center justify-between gap-2 border-b border-outline-variant/70 bg-surface-container/50 px-3 py-2">
        <span className="ui-label">{title}</span>
        <Link
          href={href}
          className="text-xs font-medium text-on-surface-variant hover:text-on-surface hover:underline"
        >
          View all →
        </Link>
      </header>
      {children}
    </section>
  )
}

function BlockedBanner({
  readiness,
}: {
  readiness: NonNullable<ReturnType<typeof useWorkflowReadiness>["data"]>
}) {
  const missing = readiness.connections.filter(
    (entry) => entry.status === "needs_connect",
  )
  return (
    <div className="flex flex-wrap items-center gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3">
      <TriangleAlert className="size-4 shrink-0 text-amber-600 dark:text-amber-500" />
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-on-surface">
          Can&apos;t run — {missing.length > 0
            ? `${missing.map((entry) => entry.label).join(", ")} not connected`
            : "setup incomplete"}
        </p>
        <p className="text-xs text-on-surface-variant">
          Connect the missing account and this workflow can run again.
        </p>
      </div>
      <Button asChild className="shrink-0">
        <Link href="/integrations">
          <PlugZap />
          Connect
        </Link>
      </Button>
    </div>
  )
}

/**
 * Vitals, in the reference's card shape: a WHITE frame around a GREY inset
 * panel that holds the icon, label and value. Measured off the workflow
 * reference — the grey panel matching the page tone is what makes the white
 * read as a border rather than a fill.
 */
function VitalsCards({
  vitals,
}: {
  vitals: { total: number; success: number | null; lastRun: string | null; trigger: string | null }
}) {
  const cells = [
    { icon: Activity, label: "Total Runs", value: vitals.total > 0 ? vitals.total.toLocaleString() : "—" },
    {
      icon: BadgeCheck,
      label: "Success Rate",
      value: vitals.success === null ? "—" : `${vitals.success}%`,
      // Same thresholds as the list, so a colour means one thing everywhere.
      tone:
        vitals.success === null
          ? undefined
          : vitals.success < 70
            ? "text-rose-600 dark:text-rose-400"
            : vitals.success < 90
              ? "text-amber-600 dark:text-amber-500"
              : "text-emerald-600 dark:text-emerald-400",
    },
    { icon: Clock3, label: "Last Run", value: vitals.lastRun ? relativeTime(vitals.lastRun) : "Not run yet" },
    { icon: Zap, label: "Trigger", value: vitals.trigger ?? "—", capitalize: true },
  ]
  return (
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
      {cells.map((cell) => (
        <div
          key={cell.label}
          className="card-raised flex flex-col rounded-xl border border-outline-variant bg-card p-2.5"
        >
          <div className="flex flex-col gap-3 rounded-lg bg-surface-container px-3.5 py-3">
            <div className="flex items-center gap-2">
              <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-surface-bright ring-1 ring-outline-variant/60">
                <cell.icon className="size-3.5 text-on-surface-variant" />
              </span>
              <span className="truncate text-sm text-on-surface-variant">{cell.label}</span>
            </div>
            <span
              className={cn(
                "truncate text-metric text-on-surface",
                cell.capitalize && "capitalize",
                cell.tone,
              )}
            >
              {cell.value}
            </span>
          </div>
        </div>
      ))}
    </div>
  )
}

/**
 * Files this workflow has produced, newest first, each stamped with the run
 * that made it.
 *
 * Keyed by FILE rather than by run because "get me last month's GST sheet" is
 * the actual question — but the run stays visible, since that is where the
 * output legally comes from.
 */
function OutputsPanel({ runs }: { runs: WorkflowRunListItem[] }) {
  const completed = runs
    .filter((run) => run.status === "completed")
    .slice(0, OUTPUT_RUN_DEPTH)

  const details = useQueries({
    queries: completed.map((run) => ({
      queryKey: ["run-outputs", run.id],
      queryFn: () => getRun(run.id),
      staleTime: 5 * 60_000,
    })),
  })

  const loading = details.some((query) => query.isLoading)
  const files = details.flatMap((query, index) => {
    const run = completed[index]
    const outputs = query.data?.outputs_json ?? []
    return outputs.map((output, position) => ({
      key: `${run.id}:${position}`,
      // Outputs are free-form JSON, so read defensively and fall back to
      // something honest rather than rendering "undefined".
      name:
        (typeof output.name === "string" && output.name) ||
        (typeof output.filename === "string" && output.filename) ||
        `Output ${position + 1}`,
      url: typeof output.url === "string" ? output.url : null,
      runId: run.id,
      at: run.ended_at ?? run.created_at,
    }))
  })

  if (loading) {
    return <p className="px-4 py-10 text-center text-sm text-on-surface-variant">Loading outputs…</p>
  }
  if (files.length === 0) {
    return (
      <p className="px-4 py-10 text-center text-sm text-on-surface-variant">
        No outputs yet — they appear here once a run completes.
      </p>
    )
  }
  return (
    <>
      <ul className="divide-y divide-outline-variant/50">
        {files.map((file) => (
          <li key={file.key} className="flex items-center gap-3 px-4 py-2.5">
            <FileText className="size-4 shrink-0 text-on-surface-variant" />
            <span className="min-w-0 flex-1 truncate text-sm text-on-surface">{file.name}</span>
            <span className="shrink-0 text-xs text-on-surface-variant">
              {formatDateTime(file.at)}
            </span>
            <Link
              href={`/runs/${file.runId}`}
              className="shrink-0 text-xs text-on-surface-variant hover:text-on-surface hover:underline"
            >
              run
            </Link>
            {file.url ? (
              <a
                href={file.url}
                className="shrink-0 rounded-md p-1 text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
                aria-label={`Download ${file.name}`}
              >
                <Download className="size-3.5" />
              </a>
            ) : null}
          </li>
        ))}
      </ul>
      <p className="border-t border-outline-variant/70 px-4 py-2.5 text-xs text-on-surface-variant">
        From the last {OUTPUT_RUN_DEPTH} completed runs
      </p>
    </>
  )
}

const RUN_ICON = {
  completed: { icon: CheckCircle2, tone: "text-emerald-600 dark:text-emerald-400" },
  failed: { icon: XCircle, tone: "text-rose-600 dark:text-rose-400" },
  cancelled: { icon: XCircle, tone: "text-on-surface-variant" },
  waiting_approval: { icon: Clock3, tone: "text-amber-600 dark:text-amber-500" },
  running: { icon: Clock3, tone: "text-blue-600 dark:text-blue-400" },
  queued: { icon: Clock3, tone: "text-on-surface-variant" },
  skipped: { icon: XCircle, tone: "text-on-surface-variant" },
} as const

/** A PREVIEW, not a table. `/runs?workflow_id=…` is the real one, reached from
 *  the rail card's own header link. */
function ActivityPanel({ runs }: { runs: WorkflowRunListItem[] }) {
  const recent = runs.slice(0, 5)
  if (recent.length === 0) {
    return (
      <p className="px-4 py-10 text-center text-sm text-on-surface-variant">
        No runs yet.
      </p>
    )
  }
  return (
    <>
      {/* The pattern first, then the detail: thirty outcomes in the space five
          rows would take. */}
      <div className="border-b border-outline-variant/50 px-4 py-3">
        <RunStrip runs={runs} limit={30} />
      </div>
      <ul className="divide-y divide-outline-variant/50">
        {recent.map((run) => {
          const meta = RUN_ICON[run.status] ?? RUN_ICON.queued
          const Icon = meta.icon
          const duration =
            run.started_at && run.ended_at
              ? `${Math.max(
                  1,
                  Math.round(
                    (new Date(run.ended_at).getTime() - new Date(run.started_at).getTime()) / 1000,
                  ),
                )}s`
              : "—"
          return (
            <li key={run.id}>
              <Link
                href={`/runs/${run.id}`}
                className="flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-surface-container/40"
              >
                {/* A glyph column, not five stacked pills — one ✗ among ✓s is
                    findable at a glance; a wall of colour is not. */}
                <Icon className={cn("size-4 shrink-0", meta.tone)} />
                <span className="w-36 shrink-0 text-sm text-on-surface">
                  {relativeTime(run.ended_at ?? run.created_at)}
                </span>
                <span className="w-24 shrink-0 text-xs capitalize text-on-surface-variant">
                  {run.trigger_source}
                </span>
                <span className="w-12 shrink-0 text-xs tabular-nums text-on-surface-variant">
                  {duration}
                </span>
                <span className="min-w-0 flex-1 truncate text-xs text-on-surface-variant">
                  {run.status === "waiting_approval" ? "Waiting for approval" : ""}
                </span>
                <ArrowRight className="size-3.5 shrink-0 text-on-surface-variant/50" />
              </Link>
            </li>
          )
        })}
      </ul>
      <p className="border-t border-outline-variant/70 px-3 py-2 text-xs text-on-surface-variant">
        Last {recent.length} of {runs.length}
        {runs.length >= 25 ? "+" : ""}
      </p>
    </>
  )
}
