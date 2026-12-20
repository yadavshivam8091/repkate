/**
 * The canvas chrome's schedule line.
 *
 * The cron reading lives in `lib/schedule` — one place, both directions — so
 * this is only the shape adapter the chrome needs.
 */

import { describeSchedule } from "@/lib/schedule"
import type { WorkflowJson, WorkflowScheduler } from "@/lib/sdk/contract/workflow-json"

export type ScheduleLike = {
  cron_expression: string
  timezone: string
  status?: string | null
}

export function summarizeSchedule(schedule: ScheduleLike | WorkflowScheduler | null | undefined) {
  return describeSchedule(schedule)
}

/**
 * Which schedule is the CURRENT one — the document's or the saved list's.
 *
 * With an unsaved draft in play the document is the newer answer, and without
 * one the saved schedule is: a schedule is its own API, so the two can disagree
 * for as long as a draft is open. Shared because the canvas and the agent stage
 * both have to say the same thing about when it runs.
 */
export function currentSchedule(
  workflow: WorkflowJson | null,
  schedules: ScheduleLike[],
  hasPendingDraft: boolean,
): ScheduleLike | WorkflowScheduler | null {
  const saved = schedules.find((s) => s.status !== "canceled") ?? null
  // The authored schedule lives on the document as a `logic.schedule.cron`
  // TRIGGER, not on `scheduler` (the chat author never writes that field) —
  // live, a workflow saved with "Every day at 9:00 AM" rendered its trigger
  // card as "Not set" in amber because only `scheduler` was consulted.
  const authored = workflow?.scheduler ?? cronTrigger(workflow)
  return hasPendingDraft ? (authored ?? saved) : (saved ?? authored)
}

function cronTrigger(workflow: WorkflowJson | null): ScheduleLike | null {
  const trigger = workflow?.triggers?.find(
    (t) => t.capabilityRef === "logic.schedule.cron",
  )
  const input = (trigger?.input ?? {}) as { cron_expression?: unknown; timezone?: unknown }
  if (typeof input.cron_expression !== "string" || !input.cron_expression) return null
  return {
    cron_expression: input.cron_expression,
    timezone: typeof input.timezone === "string" ? input.timezone : "",
  }
}
