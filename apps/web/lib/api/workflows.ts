import { fetchEventSource } from "@microsoft/fetch-event-source"

import type { ClarificationItem } from "@/lib/sdk/contract/interactions"

import {
  API_BASE_URL,
  ApiError,
  apiDelete,
  apiGet,
  apiPost,
  getFreshAccessToken,
} from "@/lib/api/client"
import type { WorkflowKind } from "@/lib/sdk/contract/workflow-json"
import type { Page } from "@/lib/api/types"

export type WorkflowBadge = "draft" | "live" | "live_editing" | "paused" | "archived"

/** `WorkflowListItemOut` — GET /api/v1/workflow-orchestration/workflows */
export type WorkflowListItem = {
  id: string
  name: string
  status: string
  /** Step-by-step procedure, or an assistant that decides at run time. Every
   *  "what is in this app" surface reads this list, and the two must not
   *  render identically. */
  kind?: WorkflowKind
  badge: WorkflowBadge
  active_version_id: string | null
  draft_version_id: string | null
  created_at: string
  updated_at: string
  /** What set the most recent run going. */
  trigger: string | null
  runs: number
  /** null = nothing has finished yet, which is NOT the same as 0% — a workflow
   *  that has never completed a run must not be shown as failing. */
  success_rate: number | null
  last_run_at: string | null
  /** Provider slugs this workflow touches, in step order. Powers USES. */
  providers: string[]
}

export type ListWorkflowsParams = {
  status?: string
  cursor?: string
  limit?: number
}

const BASE = "/api/v1/workflow-orchestration"

/** GET /api/v1/workflow-orchestration/workflows — account workflows with state badge. */
export async function listWorkflows(
  params: ListWorkflowsParams = {},
): Promise<Page<WorkflowListItem>> {
  return apiGet<Page<WorkflowListItem>>(`${BASE}/workflows`, {
    params: { status: params.status, cursor: params.cursor, limit: params.limit ?? 50 },
  })
}

/** Fields returned by GET /workflows/{id} (the Workflow identity object). */
export type WorkflowDetail = {
  id: string
  name: string
  status: string
  /** What kind of thing this is — the record's own answer, and the fallback when
   *  the stored document does not carry one. */
  kind?: WorkflowKind

  badge?: WorkflowBadge
  active_version_id: string | null
  draft_version_id: string | null
  created_at: string
  updated_at: string
}

type RawWorkflowDetail = Partial<WorkflowDetail> & {
  id: string
  name: string
  status: string
  activeVersionId?: string | null
  draftVersionId?: string | null
}

/** GET /api/v1/workflow-orchestration/workflows/{id} — single workflow detail. */
export async function getWorkflow(workflowId: string): Promise<WorkflowDetail> {
  const raw = await apiGet<RawWorkflowDetail>(`${BASE}/workflows/${workflowId}`)
  return {
    ...raw,
    active_version_id: raw.active_version_id ?? raw.activeVersionId ?? null,
    draft_version_id: raw.draft_version_id ?? raw.draftVersionId ?? null,
    created_at: raw.created_at ?? "",
    updated_at: raw.updated_at ?? "",
  }
}

/** GET /api/v1/workflow-orchestration/workflows/{id}/versions/{versionId} — full workflow_json. */
export async function getVersionJson(workflowId: string, versionId: string): Promise<Record<string, unknown>> {
  const raw = await apiGet<Record<string, unknown>>(`${BASE}/workflows/${workflowId}/versions/${versionId}`)
  const workflowJson = raw.workflowJson
  return workflowJson && typeof workflowJson === "object" && !Array.isArray(workflowJson)
    ? workflowJson as Record<string, unknown>
    : raw
}

// ─── Readiness ──────────────────────────────────────────────────────────────

export type RequirementOut = {
  key: string
  type: string
  label: string | null
  provider_ref: string | null
  required: boolean
  resolve_at: "provision" | "runtime"
  capability: string | null
  portal: string | null
  connector: string | null
}

export type ConnectionRequirementOut = {
  key: string
  provider_ref: string
  requirement_refs: string[]
  label: string
  required: boolean
  resolve_at: "provision" | "runtime"
  required_at: "provision" | "runtime" | "optional"
  status: "connected" | "needs_connect" | "coming_soon"
  requires_connection: boolean
  available: boolean
  connected: boolean
  needs_connection: boolean
  blocks_provisioning: boolean
  connect: {
    provider_ref: string
    connection_type?: string | null
    deep_link?: Record<string, unknown> | null
  } | null
}

export type ReadinessOut = {
  ready: boolean
  /**
   * Unmet REQUIREMENTS — connections and portals. Not "everything that blocks
   * publishing", which is the reading its name invites: a workflow whose only
   * blocker is an empty step field comes back `ready: false` with `missing: []`,
   * because that blocker is a question, and questions live in `outstanding`.
   */
  missing: RequirementOut[]
  satisfied: RequirementOut[]
  connections: ConnectionRequirementOut[]
  /** Everything a person still has to answer, keyed `${step_id}.${field}` —
   *  connections first, then declared blanks, then step parameters. This is the
   *  list to render when asking "what is left to do". */
  outstanding: ClarificationItem[]
}

/** GET /api/v1/workflow-orchestration/workflows/{id}/readiness */
export async function getReadiness(workflowId: string): Promise<ReadinessOut> {
  return apiGet<ReadinessOut>(`${BASE}/workflows/${workflowId}/readiness`)
}

// ─── Orchestration jobs ──────────────────────────────────────────────────────

// ─── Deploy ──────────────────────────────────────────────────────────────────

/** One frame of a publish. `step` is null on the terminal frames. */
export type DeployFrame = {
  type: "started" | "step" | "completed" | "failed"
  step: "validating" | "provisioning" | "scheduling" | "promoting" | null
  detail: string | null
  /** Readiness keys on a `failed` frame, so the UI can name what to fix. */
  blockers?: string[]
  workflow_id?: string
  version_id?: string
}

/**
 * Publish, streamed. Resolves when the stream closes; the terminal frame says
 * whether it worked. Server-side the work is detached, so navigating away does
 * not cancel a publish in flight — it only stops us watching it.
 */
export async function streamDeploy(
  workflowId: string,
  onFrame: (frame: DeployFrame) => void,
  signal?: AbortSignal,
): Promise<void> {
  await fetchEventSource(`${API_BASE_URL}${BASE}/workflows/${workflowId}/deploy`, {
    method: "POST",
    signal,
    openWhenHidden: true,
    headers: { Accept: "text/event-stream" },
    fetch: async (input, init) => {
      const token = await getFreshAccessToken()
      const headers = new Headers(init?.headers)
      if (token) headers.set("Authorization", `Bearer ${token}`)
      return fetch(input, { ...init, headers })
    },
    onopen: async (response) => {
      if (!response.ok) throw new ApiError(response.status, `Publish failed (${response.status})`)
    },
    onmessage: (message) => {
      if (!message.data) return
      try {
        const envelope = JSON.parse(message.data) as { value?: DeployFrame }
        if (envelope.value) onFrame(envelope.value)
      } catch {
        // A malformed frame shouldn't kill an otherwise healthy publish.
      }
    },
    onclose: () => {},
    onerror: (error) => {
      throw error
    },
  })
}

// ─── Manual run ──────────────────────────────────────────────────────────────

export type TriggerRunRequest = {
  inputs?: Record<string, unknown>
  session_id?: string | null
  /** Run the current draft once, before the part is switched on. */
  trial?: boolean
}

export type TriggerRunOut = {
  idempotency_key: string
}

/** POST /api/v1/workflow-orchestration/workflows/{id}/run (202) */
export async function triggerRun(workflowId: string, body: TriggerRunRequest = {}): Promise<TriggerRunOut> {
  return apiPost<TriggerRunOut>(`${BASE}/workflows/${workflowId}/run`, body)
}

// ─── Lifecycle ───────────────────────────────────────────────────────────────
// All three routes already existed on the backend and had no client — see
// tests/architecture/openapi_routes.golden.txt. Nothing new was added there.

/** POST /workflow-orchestration/workflows/{id}/pause — stop future triggers. */
export async function pauseWorkflow(workflowId: string): Promise<void> {
  await apiPost<void>(`${BASE}/workflows/${workflowId}/pause`, {})
}

/** POST /workflow-orchestration/workflows/{id}/resume */
export async function resumeWorkflow(workflowId: string): Promise<void> {
  await apiPost<void>(`${BASE}/workflows/${workflowId}/resume`, {})
}

/** DELETE /workflow-orchestration/workflows/{id} */
export async function deleteWorkflow(workflowId: string): Promise<void> {
  await apiDelete<void>(`${BASE}/workflows/${workflowId}`)
}

// ─── Activity log ────────────────────────────────────────────────────────────

/** One row of the workflow's own activity log — authoring AND run events share
 *  it, which is what lets "it broke at 09:02" sit next to "someone published at
 *  08:41". Items are loosely typed at the edge because the backend returns
 *  `list[dict]`; read defensively. */
export type WorkflowEvent = {
  event_id: string
  workflow_id: string
  workflow_version_id?: string | null
  run_id?: string | null
  event_type: string
  sequence: number
  timestamp: string
  actor_user_id?: string | null
  message?: string | null
  payload?: Record<string, unknown>
}

export type WorkflowEventsOut = {
  items: WorkflowEvent[]
  latest_sequence: number
}

/** GET /workflow-orchestration/workflows/{id}/events */
export async function listWorkflowEvents(
  workflowId: string,
  params: { after_sequence?: number; limit?: number } = {},
): Promise<WorkflowEventsOut> {
  return apiGet<WorkflowEventsOut>(`${BASE}/workflows/${workflowId}/events`, {
    params: { after_sequence: params.after_sequence, limit: params.limit ?? 200 },
  })
}
