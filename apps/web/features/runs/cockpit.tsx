"use client"

/**
 * The run page as four panes, each one a section that owns its own scroll:
 *
 *   ┌────────┬──────────────────────┬──────────────┐
 *   │ STEPS  │  SCREEN (live view)  │ STEP DETAIL  │
 *   │        ├──────────────────────┤              │
 *   │        │  ACTIVITY            │ OUTPUT       │
 *   └────────┴──────────────────────┴──────────────┘
 *
 * The rail is the index: clicking a step drives the detail pane, and a gate
 * (OTP / approval / input) renders inside that pane, on the step that raised it
 * (`user_interaction.op_id`) — so what is blocked and what unblocks it sit
 * together. Screen, activity and output do not move when you browse steps.
 */

import { useMemo, useState, type KeyboardEvent, type ReactNode } from "react"
import { AlertTriangle, ArrowRight, ChevronDown, Globe2, Loader2, Lock, RotateCw } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { KeyValueRows, MetaItem } from "@/components/ui/meta-row"
import { StatusChip } from "@/components/ui/status-chip"
import type { ActivityItem } from "@/features/runs/panels"
import { RunGateCard } from "@/features/runs/run-gate-card"
import { isPendingInteraction, type RunInteraction } from "@/lib/api/interactions"
import { triggerRun } from "@/lib/api/workflows"
import { isTerminalRun, type RunStep, type WorkflowRunDetail } from "@/lib/api/runs"
import {
  formatClockTime,
  formatDateTime,
  formatDuration,
  formatDurationSeconds,
  shortId,
} from "@/lib/format"
import { RUN_STATUS_META, STEP_STATUS_META, statusMeta } from "@/lib/status"
import { cn } from "@/lib/utils"

/** A gate names the operation that raised it; the scoreboard names the step.
 *  When the two ids line up the gate is anchored to that step — when they do
 *  not (the backend may not carry the step id yet) it falls back to whatever
 *  step is running, which is the step that raised it in practice. */
export function anchorGates(
  interactions: RunInteraction[],
  steps: RunStep[],
): { byStep: Map<string, RunInteraction>; floating: RunInteraction[] } {
  const byStep = new Map<string, RunInteraction>()
  const floating: RunInteraction[] = []
  for (const interaction of interactions.filter(isPendingInteraction)) {
    const stepId = interaction.op_id
    if (stepId && steps.some((step) => step.step_id === stepId)) byStep.set(stepId, interaction)
    else floating.push(interaction)
  }
  return { byStep, floating }
}

function stepDuration(step: RunStep): string | null {
  if (step.duration_ms != null) return formatDurationSeconds(Math.round(step.duration_ms / 1000))
  if (step.started_at && !step.completed_at) return formatDuration(step.started_at, null)
  return null
}

/** Every pane is the same shell: a titled section that scrolls inside itself,
 *  so one long log can never push another section off the screen. */
function Pane({
  title,
  icon,
  action,
  children,
  collapsible = false,
  className,
  bodyClassName,
}: {
  title: ReactNode
  icon?: ReactNode
  action?: ReactNode
  children: ReactNode
  /** Minimise to the header row — for sections that are reference, not focus. */
  collapsible?: boolean
  className?: string
  bodyClassName?: string
}) {
  const [open, setOpen] = useState(true)
  const shown = !collapsible || open

  return (
    <Card
      className={cn(
        "min-h-0 gap-0 overflow-hidden py-0",
        className,
        // Minimised means minimised: drop the caller's flex-1 / min-height so the
        // pane shrinks to its header row instead of holding the space open.
        !shown && "min-h-0 flex-none",
      )}
    >
      <CardHeader
        // The whole header row is the toggle, not just the chevron.
        {...(collapsible
          ? {
              role: "button" as const,
              tabIndex: 0,
              "aria-expanded": open,
              onClick: () => setOpen(!open),
              onKeyDown: (event: KeyboardEvent) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault()
                  setOpen(!open)
                }
              },
            }
          : {})}
        className={cn(
          "flex shrink-0 flex-row items-center justify-between gap-2 border-b border-outline-variant/70 bg-surface-container/50 px-3 py-2",
          collapsible && "cursor-pointer select-none hover:bg-surface-container/80",
        )}
      >
        <CardTitle className="flex min-w-0 items-center gap-2 text-sm">
          {collapsible ? (
            <ChevronDown
              aria-hidden
              className={cn(
                "size-3.5 shrink-0 text-on-surface-variant transition-transform",
                !open && "-rotate-90",
              )}
            />
          ) : null}
          {icon}
          <span className="truncate">{title}</span>
        </CardTitle>
        {action}
      </CardHeader>
      {shown ? (
        <CardContent className={cn("min-h-0 flex-1 overflow-y-auto p-3", bodyClassName)}>
          {children}
        </CardContent>
      ) : null}
    </Card>
  )
}

/* ───────────────────────── 1 · Steps ───────────────────────── */

export function StepsPane({
  steps,
  selectedStepId,
  gateSteps,
  onSelect,
  footer,
  className,
}: {
  steps: RunStep[]
  selectedStepId: string | null
  /** Step ids with a gate waiting — the rail is where you notice. */
  gateSteps: Set<string>
  onSelect: (stepId: string) => void
  /** Pinned under the list — the run-level action belongs with the tree. */
  footer?: ReactNode
  className?: string
}) {
  const done = steps.filter((s) => s.status === "completed" || s.status === "skipped").length
  const runningIndex = steps.findIndex((s) => s.status === "running")
  const failedIndex = steps.findIndex((s) => s.status === "failed")
  const position =
    failedIndex >= 0 ? failedIndex + 1 : runningIndex >= 0 ? runningIndex + 1 : done

  return (
    <Pane
      title="Steps"
      action={
        steps.length > 0 ? (
          <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
            {Math.min(position, steps.length)} / {steps.length}
          </span>
        ) : null
      }
      className={className}
      bodyClassName="p-1.5"
    >
      {steps.length === 0 ? (
        <p className="px-2 py-6 text-center text-xs text-muted-foreground">
          Steps appear here as the run starts.
        </p>
      ) : (
        <ol className="flex flex-col gap-0.5">
          {steps.map((step, i) => {
            const meta = statusMeta(STEP_STATUS_META, step.status, "pending")
            const Icon = meta.icon
            const selected = step.step_id === selectedStepId
            const needsYou = gateSteps.has(step.step_id)
            const duration = stepDuration(step)
            return (
              <li key={step.step_id}>
                <button
                  type="button"
                  onClick={() => onSelect(step.step_id)}
                  aria-current={selected}
                  className={cn(
                    "flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors",
                    selected ? "bg-surface-container" : "hover:bg-surface-container/60",
                    needsYou && "ring-1 ring-amber-400/70",
                  )}
                >
                  <span className="w-4 shrink-0 text-[11px] tabular-nums text-muted-foreground">
                    {i + 1}
                  </span>
                  {Icon ? (
                    <Icon
                      aria-hidden
                      className={cn("size-3.5 shrink-0", meta.text, meta.spin && "animate-spin")}
                    />
                  ) : null}
                  <span className="min-w-0 flex-1 truncate text-xs text-on-surface">
                    {step.step_label ?? step.step_id}
                  </span>
                  {needsYou ? (
                    <span className="shrink-0 rounded-full bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-600 dark:text-amber-400">
                      Needs you
                    </span>
                  ) : duration ? (
                    <span className="shrink-0 text-[11px] tabular-nums text-muted-foreground">
                      {duration}
                    </span>
                  ) : null}
                </button>
              </li>
            )
          })}
        </ol>
      )}
      {footer ? (
        <div className="sticky bottom-0 mt-2 border-t border-outline-variant/60 bg-card pt-2">
          {footer}
        </div>
      ) : null}
    </Pane>
  )
}

/* ─────────────────── Run detail (top of the page) ─────────────────── */

/** Run-level retry — same label and behaviour as the timeline card's, so the
 *  two surfaces read as one action. */
function RetryNowButton({
  run,
  workflowName,
  variant = "default",
  className,
}: {
  run: WorkflowRunDetail
  workflowName: string | null
  variant?: "default" | "outline"
  className?: string
}) {
  const [retrying, setRetrying] = useState(false)
  async function handleRetry() {
    if (retrying) return
    setRetrying(true)
    try {
      await triggerRun(run.workflow_id)
      toast.success(`Run queued for "${workflowName ?? "this workflow"}"`)
    } catch {
      toast.error("Failed to queue run. Please try again.")
    } finally {
      setRetrying(false)
    }
  }
  return (
    <Button
      variant={variant}
      className={cn("gap-1.5", className)}
      disabled={retrying}
      onClick={() => void handleRetry()}
    >
      <RotateCw className={cn("size-4", retrying && "animate-spin")} />
      {retrying ? "Queuing" : "Retry Now"}
    </Button>
  )
}

/** What this run IS — name, status and its timings. Where it got to lives in
 *  the step panel, so it is not repeated here. */
export function RunHeaderBar({
  run,
  workflowName,
  action,
  className,
}: {
  run: WorkflowRunDetail
  workflowName: string | null
  /** Page-scoped status, e.g. the stream's live indicator. */
  action?: ReactNode
  className?: string
}) {
  const meta = statusMeta(RUN_STATUS_META, run.status, "queued")
  const failed = run.status === "failed" || run.status === "cancelled"

  return (
    <div className={cn("shrink-0 border-b border-outline-variant/60 pb-3", className)}>
      <div className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="truncate text-title-lg text-on-surface">
            {workflowName ?? `Run ${shortId(run.id)}`}
          </span>
          <StatusChip meta={meta} size="sm" />
          <div className="ml-auto flex items-center gap-3">
            {action}
            {failed ? <RetryNowButton run={run} workflowName={workflowName} /> : null}
          </div>
        </div>

        {/* Flex, not a grid: a grid's column count split these five fields
            across two lines as soon as the column narrowed. */}
        <div className="flex flex-wrap gap-x-10 gap-y-3">
          <MetaItem label="Started" value={formatDateTime(run.started_at, { second: "2-digit" })} />
          <MetaItem label="Ended" value={formatDateTime(run.ended_at, { second: "2-digit" })} />
          <MetaItem label="Duration" value={formatDuration(run.started_at, run.ended_at)} />
          <MetaItem label="Trigger" value={run.trigger_source} />
          <MetaItem label="Run id" value={shortId(run.id)} />
        </div>
      </div>
    </div>
  )
}

/* ─────────────── Optional surfaces: browser session · gate ─────────────── */

/** Only rendered while a browser step is running — with no session there is
 *  nothing to frame. */
export function BrowserFrame({ step, className }: { step: RunStep; className?: string }) {
  return (
    <Card className={cn("min-h-0 gap-0 overflow-hidden py-0", className)}>
      <div className="flex shrink-0 items-center gap-2 border-b border-outline-variant/70 bg-surface-container/60 px-2 py-1.5">
        <span className="flex gap-1">
          <span className="size-2 rounded-full bg-red-400" />
          <span className="size-2 rounded-full bg-amber-400" />
          <span className="size-2 rounded-full bg-emerald-400" />
        </span>
        <span className="min-w-0 flex-1 truncate rounded-md bg-card px-2 py-0.5 text-center text-xs text-on-surface-variant">
          {step.step_label ?? step.step_id}
        </span>
        <Globe2 aria-hidden className="size-3.5 shrink-0 text-on-surface-variant" />
      </div>
      <div className="flex min-h-48 flex-1 items-center justify-center bg-surface-container-low/60 p-6 text-center">
        <div className="flex flex-col items-center gap-2">
          <Loader2 className="size-5 animate-spin text-on-surface-variant" />
          <p className="text-sm font-medium text-on-surface">Live browser session</p>
          <p className="max-w-xs text-xs text-muted-foreground">
            The view of the automated browser appears here while this step runs.
          </p>
        </div>
      </div>
    </Card>
  )
}

/** Only rendered when a step is actually waiting on the user. */
export function GateBand({
  gate,
  step,
  waking,
  onAnswer,
  className,
}: {
  gate: RunInteraction | null
  step: RunStep | null
  waking: boolean
  onAnswer: (interaction: RunInteraction, value: Record<string, unknown>) => Promise<void>
  className?: string
}) {
  if (!gate && !waking) return null
  return (
    <div
      className={cn(
        "shrink-0 rounded-xl border border-amber-400/60 bg-amber-50/60 p-3 dark:bg-amber-950/20",
        className,
      )}
    >
      <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-amber-700 dark:text-amber-300">
        <Lock aria-hidden className="size-3.5" />
        Action required
        {step ? <span className="font-normal">· {step.step_label ?? step.step_id}</span> : null}
      </p>
      {waking ? (
        <p className="flex items-center gap-2 text-xs text-on-surface">
          <Loader2 className="size-3.5 animate-spin text-on-surface-variant" />
          Answer accepted — waking the run…
        </p>
      ) : gate ? (
        <RunGateCard interaction={gate} onAnswer={(value) => onAnswer(gate, value)} />
      ) : null}
    </div>
  )
}

export function ActivityPane({
  activity,
  connected,
  /** When a step is selected the log scopes to it and its facts head the
   *  section — clicking a step in the tree is how you read one step. */
  step,
  onClearStep,
  className,
}: {
  activity: ActivityItem[]
  connected: boolean
  step: RunStep | null
  onClearStep: () => void
  className?: string
}) {
  const [open, setOpen] = useState(true)
  const meta = step ? statusMeta(STEP_STATUS_META, step.status, "pending") : null
  const rows = useMemo(
    () => (step ? activity.filter((item) => item.step_id === step.step_id) : activity),
    [activity, step],
  )

  return (
    <Card
      className={cn(
        "min-h-0 gap-0 overflow-hidden py-0",
        className,
        !open && "min-h-0 flex-none",
      )}
    >
      <div
        role="button"
        tabIndex={0}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
        onKeyDown={(event) => {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault()
            setOpen(!open)
          }
        }}
        className="flex shrink-0 cursor-pointer select-none flex-wrap items-center gap-2 border-b border-outline-variant/70 bg-surface-container/50 px-3 py-2 hover:bg-surface-container/80"
      >
        <ChevronDown
          aria-hidden
          className={cn(
            "size-3.5 shrink-0 text-on-surface-variant transition-transform",
            !open && "-rotate-90",
          )}
        />
        <span className="text-sm font-medium text-on-surface">Activity</span>
        {step ? (
          <>
            <span className="text-xs text-muted-foreground">·</span>
            <span className="min-w-0 truncate text-xs text-on-surface">
              {step.step_label ?? step.step_id}
            </span>
            {meta ? <StatusChip meta={meta} size="xs" /> : null}
            <button
              type="button"
              onClick={(event) => {
                event.stopPropagation()
                onClearStep()
              }}
              className="text-xs font-medium text-on-surface-variant underline-offset-2 hover:underline"
            >
              Show all
            </button>
          </>
        ) : null}
        <span className="ml-auto shrink-0 text-xs text-muted-foreground">
          {connected ? "live" : "paused"} · {rows.length}
        </span>
      </div>

      {open && step ? (
        <div className="shrink-0 border-b border-outline-variant/60 px-3 py-2">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <MetaItem label="Duration" value={stepDuration(step) ?? "—"} />
            <MetaItem label="Attempts" value={String(step.attempt_count)} />
            <MetaItem label="Started" value={formatDateTime(step.started_at, { second: "2-digit" })} />
            <MetaItem
              label="Finished"
              value={formatDateTime(step.completed_at, { second: "2-digit" })}
            />
          </div>
          {step.error_summary ? (
            <p className="mt-2 break-words rounded-lg bg-red-500/5 px-2 py-1.5 font-mono text-xs text-red-500 ring-1 ring-red-500/20">
              {step.error_summary}
            </p>
          ) : null}
        </div>
      ) : null}

      {open ? (
        <div
          className="min-h-0 flex-1 overflow-y-auto p-3"
          role="log"
          aria-live="polite"
          aria-label="Run activity log"
        >
        {rows.length === 0 ? (
          <p className="py-6 text-center text-xs text-muted-foreground">
            {step ? "Nothing logged for this step yet." : "Live events stream here as the run runs."}
          </p>
        ) : (
          <div className="flex flex-col gap-1.5 font-mono text-xs">
            {rows.map((item) => (
              <div key={item.event_id} className="flex items-start gap-3">
                <span className="shrink-0 tabular-nums text-muted-foreground">
                  {formatClockTime(item.timestamp)}
                </span>
                <span className="min-w-0 flex-1 break-words">
                  <span className="text-on-surface">{item.event_type}</span>
                  {item.message ? (
                    <span className="text-muted-foreground"> — {item.message}</span>
                  ) : null}
                </span>
              </div>
            ))}
            </div>
          )}
        </div>
      ) : null}
    </Card>
  )
}

/* ───────────────────────── 4 · Output ───────────────────────── */

export function OutputPane({
  run,
  className,
}: {
  run: WorkflowRunDetail
  className?: string
}) {
  const terminal = isTerminalRun(run.status)
  const hasOutputs = run.outputs_json.length > 0
  const hasSummary = Object.keys(run.summary_json).length > 0

  return (
    <Pane
      title="Output"
      action={
        hasOutputs ? (
          <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
            {run.outputs_json.length}
          </span>
        ) : null
      }
      collapsible
      className={className}
    >
      {hasOutputs ? (
        <div className="flex flex-col gap-3">
          {run.outputs_json.map((output, i) => (
            <div key={i} className="rounded-lg border border-outline-variant/60 p-3">
              <KeyValueRows data={output} />
            </div>
          ))}
        </div>
      ) : null}

      {hasSummary ? (
        <div className={cn(hasOutputs && "mt-3")}>
          <p className="ui-label mb-1.5">Summary</p>
          <KeyValueRows data={run.summary_json} />
        </div>
      ) : null}

      {/* No output is a real state, not a gap to fill with run metadata — the
          detail bar at the top already carries the trigger and the timings. */}
      {!hasOutputs && !hasSummary ? (
        <p className="py-6 text-center text-xs text-muted-foreground">
          {terminal ? "This run produced no output." : "Files and records the run produces appear here."}
        </p>
      ) : null}
    </Pane>
  )
}

/* ─────────────────── "another step needs you" bar ─────────────────── */

export function GateAlertBar({ label, onGo }: { label: string; onGo: () => void }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-amber-400/60 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:bg-amber-950/30 dark:text-amber-200">
      <AlertTriangle className="size-4 shrink-0" />
      <span className="min-w-0 flex-1 truncate">{label} needs you — the run is paused here.</span>
      <Button size="sm" variant="outline" onClick={onGo}>
        Go to it
        <ArrowRight />
      </Button>
    </div>
  )
}

/* ─────────────────────────── Queued ─────────────────────────── */

/** Nothing to watch yet — say so plainly instead of showing an empty cockpit. */
export function QueuedView({ run, steps }: { run: WorkflowRunDetail; steps: RunStep[] }) {
  return (
    <div className="mx-auto flex w-full max-w-xl flex-col gap-4 pt-10 text-center">
      <div className="flex flex-col items-center gap-2">
        <Loader2 className="size-6 animate-spin text-on-surface-variant" />
        <p className="text-title-lg text-on-surface">Waiting for a runtime</p>
        <p className="text-body-sm text-on-surface-variant">
          Queued {formatDuration(run.created_at, null)} ago · this page follows the run the moment it
          starts.
        </p>
      </div>
      {steps.length > 0 ? (
        <Card className="text-left">
          <CardHeader>
            <CardTitle className="text-sm">What it will do</CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="flex flex-col gap-1.5">
              {steps.map((step, i) => (
                <li key={step.step_id} className="flex gap-2 text-xs text-on-surface-variant">
                  <span className="w-4 shrink-0 tabular-nums">{i + 1}</span>
                  <span className="truncate">{step.step_label ?? step.step_id}</span>
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      ) : null}
    </div>
  )
}
