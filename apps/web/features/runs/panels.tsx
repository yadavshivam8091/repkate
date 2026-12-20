"use client"

/**
 * The two shared pieces of the runs plane: the activity-item shape derived from
 * a domain event, and the browser-step test.
 *
 * The run page's sections live in features/runs/cockpit.tsx; the feed's rows in
 * features/runs/list/.
 */

import type { RunStep } from "@/lib/api/runs"
import type { WorkflowDomainEvent } from "@/lib/sdk/contract"

// ─── Activity feed item (derived from a live/replayed domain event) ─────────────

export interface ActivityItem {
  event_id: string
  event_type: string
  message: string | null
  step_id: string | null
  timestamp: string
}

export function toActivityItem(event: WorkflowDomainEvent): ActivityItem {
  return {
    event_id: event.event_id,
    event_type: event.event_type,
    message: event.message ?? null,
    step_id: event.step_id ?? null,
    timestamp: event.timestamp,
  }
}

/** True when the run's step scoreboard shows browser-category work. */
export function isBrowserStep(step: RunStep): boolean {
  return step.step_type === "browser"
}
