import type { WorkflowStep } from "@/lib/sdk/contract/workflow-json"

/** Backend readiness tells the graph exactly which requirement refs need setup. */
function stepConfigured(
  step: WorkflowStep,
  setupRequirementRefs: Set<string>,
): boolean {
  const refs = [
    ...(step.required_refs ?? []),
    ...(step.substeps ?? []).flatMap((substep) => substep.required_refs ?? []),
  ]
  return refs.every((ref) => !setupRequirementRefs.has(ref))
}

export type StepVisualStatus = "ready" | "setup" | "gate" | "input" | "unknown"

/** Gate steps (human approval/confirmation) get the amber gate treatment. */
function isGateStep(step: WorkflowStep): boolean {
  if ((step.category ?? step.kind) === "human") return true
  if (/human\.|approval|confirm/.test(step.capabilityRef ?? step.action ?? "")) return true
  return (step.substeps ?? []).some((substep) =>
    /human\.|approval|confirm/.test(substep.type ?? ""),
  )
}

export function stepVisualStatus(
  step: WorkflowStep,
  setupRequirementRefs: Set<string>,
  /** How many of the capability's REQUIRED fields have no value. Zero is not the
   *  same as unknown: the catalogue answer may not have arrived, and a step is
   *  never called "Ready" on the strength of a fact we do not have yet. */
  missingFieldCount?: number,
): StepVisualStatus {
  if (isGateStep(step)) return "gate"
  if (!stepConfigured(step, setupRequirementRefs)) return "setup"
  // A step whose required fields are empty is NOT ready — which is what every
  // freshly added node claimed, because the only question asked was whether its
  // account was connected.
  if (missingFieldCount === undefined) return "unknown"
  return missingFieldCount > 0 ? "input" : "ready"
}
