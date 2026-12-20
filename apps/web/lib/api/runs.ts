import { apiGet } from "@/lib/api/client"
import type { Page } from "@/lib/api/types"
import type { WorkflowDomainEvent } from "@/lib/sdk/contract"

/** `WorkflowRunListItemOut` — GET /api/v1/workflow-orchestration/runs */
export type WorkflowRunListItem = {
  id: string
  workflow_id: string
  workflow_name: string | null
  workflow_version_id: string | null
  status: "queued" | "running" | "waiting_approval" | "completed" | "failed" | "cancelled" | "skipped"
  trigger_source: string
  started_at: string | null
  ended_at: string | null
  created_at: string
}

/** `RunLinks` — the run's live/read endpoints, discovered from the BE payload. */
export type RunLinks = {
  stream: string
  events: string
  steps: string
}

/** `WorkflowRunDetailOut` — GET /api/v1/workflow-orchestration/runs/{id} */
export type WorkflowRunDetail = {
  id: string
  workflow_id: string
  workflow_version_id: string | null
  status: WorkflowRunListItem["status"]
  trigger_source: string
  triggered_by_user_id: string | null
  runtime_id: string | null
  started_at: string | null
  ended_at: string | null
  created_at: string
  input_json: Record<string, unknown>
  outputs_json: Array<Record<string, unknown>>
  summary_json: Record<string, unknown>
  error_json: Record<string, unknown> | null
  /** Resume cursor: replay `links.events?after_sequence=<this>` then stream. */
  latest_event_sequence: number
  links: RunLinks
}

/** `RunStepOut` — GET {links.steps}: one scoreboard row (current state, not history). */
export type RunStep = {
  step_id: string
  step_label: string | null
  step_type: string | null
  status: "pending" | "running" | "waiting" | "completed" | "failed" | "skipped"
  started_at: string | null
  completed_at: string | null
  duration_ms: number | null
  attempt_count: number
  error_summary: string | null
}

/** `RunEventsOut` — GET {links.events}: replayable catch-up events as AG-UI envelopes. */
export type RunEventsPage = {
  items: Array<{ type: string; name: string; value: WorkflowDomainEvent }>
  latest_sequence: number
}

export type ListRunsParams = {
  status?: string
  cursor?: string
  limit?: number
}

/** GET /api/v1/workflow-orchestration/runs/{id} — run + deep metadata. */
export async function getRun(runId: string): Promise<WorkflowRunDetail> {
  return apiGet<WorkflowRunDetail>(`/api/v1/workflow-orchestration/runs/${runId}`)
}

/** GET {links.steps} — the run's step scoreboard (snapshot before the live stream). */
export async function listRunSteps(stepsPath: string): Promise<RunStep[]> {
  return apiGet<RunStep[]>(stepsPath)
}

/** GET {links.events} — catch-up: events persisted before the stream attached. */
export async function listRunEvents(
  eventsPath: string,
  afterSequence = 0,
): Promise<RunEventsPage> {
  return apiGet<RunEventsPage>(eventsPath, { params: { after_sequence: afterSequence } })
}

/** Run statuses past which polling should stop. */
export function isTerminalRun(status: WorkflowRunListItem["status"]): boolean {
  return status === "completed" || status === "failed" || status === "cancelled" || status === "skipped"
}

/** GET /api/v1/workflow-orchestration/workflows/{id}/runs — one workflow's runs. */
export async function listWorkflowRuns(
  workflowId: string,
  params: ListRunsParams = {},
): Promise<Page<WorkflowRunListItem>> {
  return apiGet<Page<WorkflowRunListItem>>(
    `/api/v1/workflow-orchestration/workflows/${workflowId}/runs`,
    { params: { status: params.status, cursor: params.cursor, limit: params.limit ?? 50 } },
  )
}

/** GET /api/v1/workflow-orchestration/runs — account-wide run feed, newest first. */
export async function listAccountRuns(
  params: ListRunsParams = {},
): Promise<Page<WorkflowRunListItem>> {
  return apiGet<Page<WorkflowRunListItem>>("/api/v1/workflow-orchestration/runs", {
    params: { status: params.status, cursor: params.cursor, limit: params.limit ?? 50 },
  })
}

// ─── View-model mapping (BE run row → the runs-table RunRow shape) ──────────────

export type RunStatusLabel = "Completed" | "Failed" | "Running" | "Waiting" | "Queued" | "Skipped"

export type RunRowVM = {
  id: string
  workflowName: string
  iconType: string
  startedTime: string
  startedDate: string
  duration: string
  stepsCompleted: number
  stepsTotal: number
  status: RunStatusLabel
  href: string
}
