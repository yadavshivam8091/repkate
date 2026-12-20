"use client"

import { useEffect, useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { readinessKey } from "@/lib/hooks/queries"
import { getReadiness } from "@/lib/api/workflows"
import { workflowKind, type WorkflowJson } from "@/lib/sdk/contract/workflow-json"
import type { Schedule } from "@/lib/api/schedules"
import { cn } from "@/lib/utils"

import { AgentCardPanel } from "./agent-panels"
import { AGENT_CARD_TITLE, type AgentCard } from "./agent-stage"
import { StepInspector, type InspectableStep } from "./step-inspector"
import { TriggerPanel } from "./trigger-panel"
import { AddStepPanel } from "./add-step-panel"
import { usePendingEditsCtx } from "./use-pending-edits"
import type { Placement } from "./authoring"

/**
 * The selected step's fields, as a sheet over the canvas.
 *
 * A SHEET rather than a pane, and the reason is the bug it fixes: the left pane
 * had to be either the palette or a step's fields, so opening one hid the other —
 * and a pending insert swallowed every node click until it was dealt with. As a
 * sheet it belongs to the SELECTION, not to the mode, so it opens in chat, canvas
 * and template alike: you can fill a field with your hands in the middle of a
 * conversation.
 *
 * It covers the canvas's right edge rather than narrowing it. Narrowing would
 * reflow the graph every time you clicked a node, which moves the thing you were
 * about to click next.
 *
 * Everything this needs is derived HERE from the document and readiness — the
 * alternative was six more props threaded through the screen, all of them
 * recomputable from `workflow` and `selectedStepId`.
 */
export function InspectorSheet({
  workflowId,
  workflow,
  selectedStepId,
  onSelectStep,
  onChanged,
  editingTrigger,
  onTriggerHandled,
  onScheduleAdded,
  onCreated,
  adding,
  onAdded,
  onAddCancelled,
  onAddStep,
  agentCard,
  onAgentCardHandled,
}: {
  workflowId: string | null
  workflow: WorkflowJson | null
  selectedStepId: string | null
  onSelectStep: (stepId: string | null) => void
  onChanged: () => void
  /** The trigger card was clicked: ask what starts this workflow, in this same
   *  right-docked sheet a step opens into. */
  editingTrigger?: boolean
  onTriggerHandled?: () => void
  onScheduleAdded?: (schedule: Schedule) => void
  onCreated?: (workflowId: string) => void
  /** A `+` was clicked: pick connector, then action, in this same sheet. The
   *  placement remembers where the new step goes. */
  adding?: { placement: Placement } | null
  /** The picked step is in the buffer under this id — flow into its fields. */
  onAdded?: (stepId: string) => void
  onAddCancelled?: () => void
  /** "Add a step after this one", from inside a step's own panel. */
  onAddStep?: (placement: Placement) => void
  /** A row of the agent stage was clicked. "When it works" is not one of these:
   *  it IS the trigger question, so the screen sends it to `editingTrigger` and
   *  the very same panel answers it for both kinds of document. */
  agentCard?: Exclude<AgentCard, "when"> | null
  onAgentCardHandled?: () => void
}) {
  const pending = usePendingEditsCtx()
  /** Swapping what the selected step does. Local to the sheet: it is a step of
   *  editing THIS step, not a selection the whole screen needs to know about. */
  const [replacing, setReplacing] = useState(false)
  const steps = useMemo(
    () => (workflow?.steps ?? []) as InspectableStep[],
    [workflow?.steps],
  )
  const index = steps.findIndex((entry) => entry.id === selectedStepId)
  const step = index >= 0 ? steps[index] : null

  // Clicking another node while the replace picker is open must not aim it at
  // the new step — the picker belongs to the step it was opened from.
  useEffect(() => setReplacing(false), [selectedStepId])

  /** Steps BEFORE this one, with the output shapes every save stamps onto the
   *  document. Referencing a later step is the dangling-reference error the
   *  validator rejects, so later ones are never offered. */
  const earlier = useMemo(
    () =>
      steps.slice(0, Math.max(index, 0)).map((entry) => ({
        id: entry.id,
        name: entry.name || entry.id,
        ref: entry.capabilityRef ?? entry.capability_ref ?? "",
        outputs: Object.keys((entry as { output?: Record<string, unknown> }).output ?? {}),
      })),
    [steps, index],
  )

  /** Steps that read this one — from the references in their own inputs. */
  const dependents = useMemo(() => {
    if (!step) return []
    const needle = `$.steps.${step.id}.`
    return steps
      .filter((entry) => entry.id !== step.id && JSON.stringify(entry.input ?? {}).includes(needle))
      .map((entry) => ({ id: entry.id, name: entry.name || entry.id }))
  }, [steps, step])

  /** What readiness still wants from this step, in the server's own words. */
  const readiness = useQuery({
    queryKey: readinessKey(workflowId),
    queryFn: () => getReadiness(workflowId as string),
    enabled: Boolean(workflowId),
    staleTime: 10_000,
  })
  /**
   * Read `outstanding`, not `missing`.
   *
   * `missing` holds unmet REQUIREMENTS — connections, keyed `connector_ref:slack`
   * — so filtering it by `get_file.` matched nothing and this section never
   * appeared, however much was actually unanswered. The questions keyed
   * `${step}.${field}` are in `outstanding`, which is also what the publish gate
   * counts, so the panel and the gate now agree.
   */
  const outstanding = useMemo(() => {
    if (!step) return []
    return (readiness.data?.outstanding ?? [])
      .filter((item) => item.section === step.id || item.key.startsWith(`${step.id}.`))
      .map((item) => item.question || item.key)
  }, [readiness.data, step])

  // Nothing selected, no trigger being chosen, nothing being added: no sheet.
  if (!step && !editingTrigger && !adding && !agentCard) return null

  return (
    // The step's config OR the trigger question, as a full-height panel docked
    // flush to the RIGHT edge of the canvas — the sidebar arrangement we had
    // before. Overlay (absolute), so the graph never reflows when it opens.
    // The trigger opens into this same sheet now, not the left pane: after the
    // step-panel redesign, opening the trigger anywhere else read as "nothing
    // happened."
    <div
      role="dialog"
      className={cn(
        "absolute inset-y-0 right-0 z-30 flex w-[24rem] max-w-[85%] flex-col overflow-hidden",
        "border-l border-outline-variant bg-card shadow-[-8px_0_24px_-16px_rgb(0_0_0/.35)]",
      )}
    >
        {agentCard ? (
          <AgentCardPanel
            card={agentCard}
            workflow={workflow}
            onClose={() => onAgentCardHandled?.()}
          />
        ) : replacing && step ? (
          <AddStepPanel
            kind="action"
            title="Replace this step"
            onPick={({ capabilityRef, label }) => {
              // `replace_step` keeps the id and the position, so references
              // pointing AT this step keep resolving and the flow is not
              // rewired around a gap. Its old input is dropped on purpose: a
              // same-named field on an unrelated capability is not guaranteed
              // to mean the same thing, so carrying it risks landing the
              // right-looking value in the wrong place.
              pending.push({
                op: "replace_step",
                step_id: step.id,
                capability_ref: capabilityRef,
                name: label,
                input: {},
              } as never)
              setReplacing(false)
            }}
            onCancel={() => setReplacing(false)}
          />
        ) : adding ? (
          <AddStepPanel
            kind="action"
            title="Add a step"
            onPick={({ capabilityRef, label }) => {
              // Buffered, not persisted: the step renders now from the local
              // doc, and the minted id (the same one the server will assign)
              // lets this sheet flow straight into the new step's fields.
              const stepId = pending.push({
                op: "add_step",
                capability_ref: capabilityRef,
                name: label,
                input: {},
                ...(adding.placement ?? {}),
              } as never)
              if (stepId) onAdded?.(stepId)
              else onAddCancelled?.()
            }}
            onCancel={() => onAddCancelled?.()}
          />
        ) : editingTrigger ? (
          <TriggerPanel
            workflowId={workflowId}
            current={workflow?.triggers?.[0]?.capabilityRef ?? null}
            // Same panel, same question — the heading matches whichever thing
            // opened it, so the stage's row and the sheet say the same words.
            title={
              workflowKind(workflow) === "agent_workflow" ? AGENT_CARD_TITLE.when : undefined
            }
            onDone={() => {
              onTriggerHandled?.()
              onChanged()
            }}
            onCreated={onCreated}
            onScheduleAdded={onScheduleAdded}
            onCancel={() => onTriggerHandled?.()}
          />
        ) : step ? (
          <StepInspector
            step={step}
            earlier={earlier}
            outstanding={outstanding}
            missing={(readiness.data?.missing ?? []).map((m) => ({
              provider_ref: m.provider_ref,
              connector: m.connector,
            }))}
            dependents={dependents}
            onBack={() => onSelectStep(null)}
            onAddAfter={() =>
              onAddStep?.({ placement: "after", anchor_step_id: step.id })
            }
            onReplace={() => setReplacing(true)}
          />
        ) : null}
    </div>
  )
}
