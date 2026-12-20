"use client"

import { CheckCircle2, CircleAlert } from "lucide-react"

import {
  PROGRESS_LABELS,
  PROGRESS_SEQUENCE,
  type ProgressStep,
} from "@/lib/sdk/contract/agui"
import type { TurnProgressState } from "@/features/conversation/stream/state"
import { cn } from "@/lib/utils"

/** The flow pane always summarizes the AUTHORING flow — both halves of it:
 *  the propose turn (find → plan → review) and the approve turn (build →
 *  check). An info turn just leaves this at whatever it last completed. */
const STAGES = [
  ...(PROGRESS_SEQUENCE.finding_capabilities ?? []),
  ...(PROGRESS_SEQUENCE.building_workflow ?? []),
] as ProgressStep[]

export function LifecycleBar({
  progress,
  live,
  hasWorkflow = false,
}: {
  progress: TurnProgressState | null
  live: boolean
  /** A document exists. Without this the bar said "Waiting for workflow…" over a
   *  four-step draft, because "no turn is running" and "nothing has been built"
   *  looked the same from here. */
  hasWorkflow?: boolean
}) {
  const activeStep = STAGES.find((step) => progress?.stages[step] === "active")
  const askingStep = STAGES.find((step) => progress?.stages[step] === "needs_info")
  const activeIndex = activeStep ? STAGES.indexOf(activeStep) : 0
  // "Ready" = the approve turn's write finished; the two halves run in
  // different turns, so the full merged list can never be all-done at once.
  const complete =
    live || progress?.stages.building_workflow === "done"
  const asking = Boolean(askingStep)
  const current = complete
    ? live
      ? "Live"
      : "Ready"
    : asking
      ? "Waiting on you"
      : activeStep
        ? PROGRESS_LABELS[activeStep]
        : hasWorkflow
          ? "Draft"
          : "Waiting for workflow…"

  return (
    <div className="shrink-0 border-b border-outline-variant bg-surface-container-lowest/95 px-4 py-2.5 backdrop-blur">
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <span className="hidden text-[11px] font-medium uppercase tracking-wide text-on-surface-variant sm:inline">
            Build progress
          </span>
          <span className="truncate text-sm font-semibold text-on-surface">
            {current}
          </span>
        </div>

        <div className="flex min-w-[96px] flex-1 items-center gap-1.5">
          {STAGES.map((step) => {
            const status = progress?.stages[step]
            const done = status === "done"
            const active = status === "active"
            return (
              <span
                key={step}
                aria-label={PROGRESS_LABELS[step]}
                title={PROGRESS_LABELS[step]}
                className={cn(
                  "h-2 min-w-0 flex-1 rounded-full transition-colors",
                  active
                    ? "animate-pulse bg-primary"
                    : done || complete
                      ? "bg-primary/80"
                      : "bg-outline-variant/70",
                )}
              />
            )
          })}
        </div>

        {asking ? (
          <span className="inline-flex shrink-0 items-center gap-1.5 text-xs font-semibold text-amber-600">
            <CircleAlert className="size-3.5" />
            Needs input
          </span>
        ) : complete ? (
          <span className="inline-flex shrink-0 items-center gap-1.5 text-xs font-semibold text-emerald-600">
            <CheckCircle2 className="size-3.5" />
            {live ? "Live" : "Ready"}
          </span>
        ) : (
          <span className="shrink-0 text-xs font-medium tabular-nums text-on-surface-variant">
            {activeIndex + 1} of {STAGES.length}
          </span>
        )}
      </div>
    </div>
  )
}
