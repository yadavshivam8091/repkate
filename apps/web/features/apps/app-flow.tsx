"use client"

/**
 * What an app DOES, as its actual pipeline: real step names, real connector
 * logos, in real order.
 *
 * This replaced a screen preview as the primary "what is this" for two reasons.
 * One, it is more legible — "Tally → Reconcile → Slack" answers the question in
 * a glance, where an empty table answers it not at all. Two, it is more robust:
 * the screen preview renders nothing when a section's spec predates the current
 * renderer, whereas the steps come from the install plan itself and are always
 * present.
 *
 * It is also the Zapier listing model ("App A → App B"), which is the pattern
 * people already read fluently for integration products.
 *
 * Data source is the setup plan (`gallery_setup`), not the workflow: a public
 * app deliberately exposes no workflow id, and `add_step` operations carry
 * everything this needs — `capability_ref` for the logo, `name` for the label.
 */

import { ArrowRight, Workflow } from "lucide-react"

import { ConnectorIcon } from "@/components/ui/connector-icon"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import { cn } from "@/lib/utils"

export type Step = { key: string; label: string; provider: string | null }

/** Steps this plan will create, in order. */
export function stepsOf(operations: WorkflowOperation[]): Step[] {
  return operations.flatMap((operation, index) => {
    // `replace_step` is what a TEMPLATE plan emits — one per step, carrying the
    // step's own capability and input so re-applying is lossless
    // (`template_plan.build_card`). `add_step` only shows up in hand-authored
    // plans. Matching add_step alone left every gallery app with an empty
    // pipeline, no connector logos and no "Accounts it uses" panel, because a
    // published app's plan is always the template kind.
    if (operation.op !== "add_step" && operation.op !== "replace_step") return []
    return [
      {
        key: `${index}:${operation.capability_ref}`,
        label: operation.name?.trim() || humanise(operation.capability_ref),
        provider: providerOf(operation.capability_ref),
      },
    ]
  })
}

/**
 * `connector.tally.gst_summary` → `tally`; anything else → null.
 *
 * Deliberately NOT the shared `providerOf` from the interactions contract: that
 * one returns `parts[1]` unconditionally, so `logic.condition.branch` yields
 * "condition" — which is not a brand and would ask the icon registry for a logo
 * that cannot exist. Only a three-part `connector.*` ref names a provider.
 */
function providerOf(capabilityRef: string): string | null {
  const parts = capabilityRef.split(".")
  if (parts.length < 3 || parts[0] !== "connector") return null
  return parts[1] || null
}

/** `connector.tally.gst_summary` → `Gst summary`. Only used when the plan gave
 *  no name — a machine ref is a poor label, but it beats a blank. */
function humanise(capabilityRef: string): string {
  const action = capabilityRef.split(".").pop() ?? capabilityRef
  const words = action.replace(/[-_]+/g, " ").trim()
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : capabilityRef
}

export function AppFlow({
  steps,
  stages = [],
  columns = [],
  header,
  className,
}: {
  /** Already resolved by the caller: `stepsOf(operations)` for a plan, or a
   *  saved workflow's own steps. Taking steps rather than operations is what
   *  lets one renderer serve a template, a clone and a built workflow. */
  steps: Step[]
  /** Stage names this area will track, from the app's own lens. */
  stages?: string[]
  /** Column headings of the screen you will get. */
  columns?: string[]
  /** The row above the pipeline — a name in view mode, a whole editable header
   *  in edit mode. Supplied by the caller so this file owns no mode logic. */
  header?: React.ReactNode
  className?: string
}) {
  if (steps.length === 0 && !header) return null

  return (
    <div
      className={cn(
        "flex flex-col gap-3 rounded-xl border border-outline-variant bg-card p-4",
        className,
      )}
    >
      {header}

      {/* Horizontal scroll rather than wrapping: a pipeline that wraps reads as
          two pipelines, and the arrow direction stops meaning anything. */}
      <ol className="flex items-stretch gap-1 overflow-x-auto pb-1">
        {steps.map((step, index) => (
          <li key={step.key} className="flex items-center gap-1">
            <div className="flex w-28 shrink-0 flex-col items-center gap-1.5 rounded-lg bg-surface-container px-2 py-2.5 text-center">
              <span
                className={cn(
                  "flex size-8 items-center justify-center rounded-lg bg-card",
                  "border border-outline-variant/60",
                )}
              >
                {step.provider ? (
                  <ConnectorIcon connector={step.provider} size={16} />
                ) : (
                  <Workflow className="size-4 text-on-surface-variant" />
                )}
              </span>
              <span className="line-clamp-2 text-[11px] leading-tight text-on-surface">
                {step.label}
              </span>
            </div>
            {index < steps.length - 1 ? (
              <ArrowRight className="size-3.5 shrink-0 text-on-surface-variant/40" />
            ) : null}
          </li>
        ))}
      </ol>

      {/* The two facts a pipeline alone cannot give you: what states this area
          will move records through, and what its screen will show. Both are
          authored by the app, so they describe THIS app rather than the product
          in general — which is what makes them worth the space. */}
      {stages.length > 0 || columns.length > 0 ? (
        <dl className="flex flex-col gap-1.5 border-t border-outline-variant/60 pt-3">
          {stages.length > 0 ? (
            <div className="flex gap-2 text-xs">
              <dt className="w-14 shrink-0 text-on-surface-variant">Tracks</dt>
              <dd className="min-w-0 text-on-surface">{stages.join(" → ")}</dd>
            </div>
          ) : null}
          {columns.length > 0 ? (
            <div className="flex gap-2 text-xs">
              <dt className="w-14 shrink-0 text-on-surface-variant">Shows</dt>
              <dd className="min-w-0 text-on-surface">{columns.join(" · ")}</dd>
            </div>
          ) : null}
        </dl>
      ) : null}
    </div>
  )
}

/**
 * Which STEPS each account is used by — "Tally · Pull GST sales", not just
 * "Tally".
 *
 * A bare logo list answers "does this touch my accounting system?" but not the
 * question right behind it: "to do what?" Someone weighing whether to hand an
 * app their GST portal credentials wants the second answer, and the plan
 * already carries it.
 */
export function connectorUsage(steps: Step[]): Array<{ provider: string; uses: string[] }> {
  const byProvider = new Map<string, string[]>()
  for (const step of steps) {
    if (!step.provider) continue
    const uses = byProvider.get(step.provider) ?? []
    // Same account used twice for the same thing is noise, not information.
    if (!uses.includes(step.label)) uses.push(step.label)
    byProvider.set(step.provider, uses)
  }
  return [...byProvider.entries()].map(([provider, uses]) => ({ provider, uses }))
}
