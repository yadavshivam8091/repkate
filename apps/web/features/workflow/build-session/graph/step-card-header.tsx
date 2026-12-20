"use client"

/**
 * The one card identity, shared by every place a step is shown: the canvas node,
 * the click-to-open popup, and (later) a plan card in chat. Extracted so "the
 * card" is a single component — a change to how a step reads happens once.
 *
 * It renders only the top ROW — icon tile · name · a trailing slot. The body
 * (description, config) is the caller's, because it differs by surface: a node
 * shows a one-line summary, the popup shows the whole form.
 */

import { CheckCircle2, Info, Lock } from "lucide-react"

import { ConnectorIcon } from "@/components/ui/connector-icon"
import type { WorkflowStep } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"

import { stepIcon } from "./step-icon"
import type { StepVisualStatus } from "./step-status"

/** Provider slug for the brand icon. Ops-authored steps carry only
 *  `capabilityRef` (`category.provider.action`); the split fields are legacy. */
function providerOf(step: WorkflowStep): string | null {
  if (step.provider) return step.provider
  const parts = (step.capabilityRef ?? "").split(".")
  return parts[0] === "connector" && parts[1] ? parts[1] : null
}

export function StepCardHeader({
  step,
  status,
  size = "node",
  subtitle,
  detail,
  trailing,
  className,
}: {
  step: WorkflowStep
  status: StepVisualStatus
  /** `node` on the canvas, `lg` in the popup — same layout, bigger tile + name. */
  size?: "node" | "lg"
  /** What the step DOES — shown directly under the name, so the card reads as
   *  "name + what it does" the same way everywhere. */
  subtitle?: string | null
  /** The amber tooltip on the needs-input marker; the specific missing fields. */
  detail?: string | null
  /** Right-side slot. When omitted, the default status glyph is shown (the
   *  node's case); the popup passes its delete + close controls instead. */
  trailing?: React.ReactNode
  className?: string
}) {
  const Icon = stepIcon(step)
  const provider = providerOf(step)
  const gate = status === "gate"
  const needsAttention = status === "setup" || status === "input"
  const lg = size === "lg"

  return (
    <div
      className={cn(
        "flex items-start gap-2.5",
        lg ? "px-4 py-3.5" : "px-4 py-3.5",
        gate ? "bg-amber-500/[0.06]" : "bg-surface-container/40",
        className,
      )}
    >
      <div
        className={cn(
          "flex shrink-0 items-center justify-center rounded-lg",
          lg ? "size-11" : "size-11",
          gate
            ? "bg-amber-500/15 text-amber-600 dark:text-amber-400"
            : provider
              ? "bg-surface-container-high"
              : "bg-primary/10 text-primary",
        )}
      >
        {provider ? (
          <ConnectorIcon connector={provider} size={lg ? 24 : 24} />
        ) : (
          <Icon className="size-6" strokeWidth={1.75} />
        )}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <p className="truncate text-base font-semibold text-on-surface">
          {step.name ?? step.id}
        </p>
        {subtitle ? (
          <p className="line-clamp-2 text-[13px] leading-snug text-on-surface-variant">
            {subtitle}
          </p>
        ) : null}
      </div>
      {trailing ?? (
        <StepStatusGlyph gate={gate} needsAttention={needsAttention} status={status} detail={detail} />
      )}
    </div>
  )
}

/** The node's default right-side marker: lock for a gate, a round orange "i"
 *  when input is needed, a quiet check when ready, nothing while unknown. */
function StepStatusGlyph({
  gate,
  needsAttention,
  status,
  detail,
}: {
  gate: boolean
  needsAttention: boolean
  status: StepVisualStatus
  detail?: string | null
}) {
  if (gate) return <Lock className="size-4 shrink-0 text-amber-600 dark:text-amber-400" />
  if (needsAttention) {
    return (
      <span
        title={detail ?? "Needs input"}
        aria-label={detail ?? "Needs input"}
        className="relative grid size-5 shrink-0 place-items-center rounded-full bg-amber-500 text-white"
      >
        {/* A soft pulsing ring so an unconfigured step draws the eye. */}
        <span className="absolute inset-0 animate-ping rounded-full bg-amber-500/60" />
        <Info className="relative size-3" strokeWidth={2.5} />
      </span>
    )
  }
  if (status === "ready") {
    return <CheckCircle2 className="size-4 shrink-0 text-emerald-500/70" />
  }
  return null
}
