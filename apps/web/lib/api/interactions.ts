import { apiGet, apiPost } from "@/lib/api/client"

/** `UserInteractionOut` — a HITL gate (approval / otp / input …) on a run. */
export type RunInteraction = {
  id: string
  interaction_type: "approval" | "otp" | "input" | "connect_ref" | string
  status: "pending" | "submitted" | "completed" | "expired" | "cancelled" | string
  source_ref: string
  run_id: string | null
  op_id: string | null
  prompt_json: Record<string, unknown>
  agui_interrupt_json: Record<string, unknown>
  response_json: Record<string, unknown> | null
}

/** Is this gate still waiting on the user? */
export function isPendingInteraction(interaction: RunInteraction): boolean {
  return interaction.status === "pending"
}

/** The human-readable prompt for a gate (falls back gracefully). */
export function interactionPrompt(interaction: RunInteraction): string {
  const p = interaction.prompt_json
  const value = (p.prompt ?? p.question ?? p.message) as unknown
  return typeof value === "string" && value.length > 0
    ? value
    : "This run is waiting for your response."
}

/** GET /api/v1/user-interactions/runs/{runId} — every gate for a run. */
export async function listRunInteractions(runId: string): Promise<RunInteraction[]> {
  return apiGet<RunInteraction[]>(`/api/v1/user-interactions/runs/${runId}`)
}

/** POST /api/v1/user-interactions/{id}/complete — answer a gate (approve / reject / value). */
export async function completeInteraction(
  interactionId: string,
  value: Record<string, unknown>,
): Promise<RunInteraction> {
  return apiPost<RunInteraction>(`/api/v1/user-interactions/${interactionId}/complete`, {
    response_json: value,
  })
}
