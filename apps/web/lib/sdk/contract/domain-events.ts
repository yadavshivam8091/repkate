/**
 * Workflow/run domain-event stream contract — the workflow/run plane.
 *
 * SEPARATE from ./events (the chat/session AG-UI plane): these are persisted
 * domain lifecycle facts fanned out live on `GET /workflows/{id}/stream` and
 * `GET /runs/{id}/stream`. Each SSE data frame is an AG-UI CUSTOM envelope
 * `{type:"CUSTOM", name:"workflow.event", value:WorkflowDomainEvent}`; on
 * connect the server sends one hello frame under name `"workflow.connection"`.
 *
 * Client rules (locked with the backend): dedupe by `event_id`; snapshot-first
 * (fetch run/workflow state from REST, then attach the stream); on disconnect,
 * refetch the snapshot and reconnect if still needed. Mirrors the backend's
 * docs/architecture/WORKFLOW_CHAT_STREAM_PLAN.md ("Workflow Event Envelope").
 */

/** Envelope `name` of domain-event frames on the workflow/run streams. */
export const WORKFLOW_EVENT_NAME = "workflow.event"



/** Run + step lifecycle transitions the backend emits on the domain streams. */
export type WorkflowDomainEventType =
  | "run.started"
  | "run.step.started"
  | "run.step.finished"
  | "run.step.error"
  | "run.completed"
  | "run.failed"
  | "run.cancelled"

/** `value` of a CUSTOM{name:"workflow.event"} frame — one persisted domain event. */
export interface WorkflowDomainEvent {
  event_id: string
  account_id: string
  workflow_id: string
  workflow_version_id: string
  run_id: string | null
  step_id: string | null
  event_type: WorkflowDomainEventType
  /** Monotonic per-workflow ordering key (durable, replayable). */
  sequence: number
  /** ISO-8601. */
  timestamp: string
  actor_user_id: string | null
  origin_session_id: string | null
  message: string | null
  payload: Record<string, unknown>
}
