import { apiPost } from "@/lib/api/client"
import type { ClarificationItem } from "@/lib/sdk/contract/agui"

const BASE = "/api/v1/workflow-orchestration"

/**
 * The one write to `workflow_json` — create (blank or from a template) and
 * edit are the same call, told apart only by `workflow_id`. Mirrors
 * `WorkflowOperationsRequest`/`Response` in
 * `workflow_service/definition/schemas/operations.py` field for field.
 */
export type WorkflowOperation =
  | {
      op: "add_step"
      placement?: "append" | "before" | "after"
      anchor_step_id?: string | null
      capability_ref: string
      name?: string | null
      input?: Record<string, unknown>
      // A client-supplied id. The server slugs+uniquifies it exactly as it does
      // its own default, so a client that mints the id (to render the step and
      // reference it before Save) gets that same id back on persist.
      step_id?: string | null
    }
  | { op: "remove_step"; step_id: string }
  | {
      op: "replace_step"
      step_id: string
      capability_ref: string
      name?: string | null
      input?: Record<string, unknown>
    }
  | { op: "rename_step"; step_id: string; name: string }
  | {
      op: "update_step_input"
      step_id: string
      set?: Record<string, unknown>
      remove?: string[]
    }
  | {
      op: "add_trigger"
      capability_ref: string
      name?: string | null
      input?: Record<string, unknown>
      replace_existing?: boolean
      /** CHANGE the trigger: drop every existing trigger first. The builder's
       *  trigger panel means "this starts it now" — without this, switching
       *  kinds (schedule → new email) stacked both. */
      replace_all?: boolean
    }
  | { op: "rename_workflow"; name: string }
  | { op: "set_workflow_input"; name: string; value: unknown }
  // ── Agent operations ──────────────────────────────────────────────────────
  // An agent workflow authors none of the above except `add_trigger`: it has no
  // steps, so it has none of the step grammar. They ride the SAME union (and so
  // the same pending buffer, the same plan card, the same reducer) because a
  // document is one kind or the other and the two op sets never mix in a batch;
  // `isAgentOperation` is what picks the endpoint on the way out.
  | { op: "set_instructions"; instructions: string }
  | {
      op: "grant_tool"
      capability_ref: string
      name?: string | null
      /** Values the author fixed, so they are not the agent's to choose. */
      pinned_input?: Record<string, unknown>
    }
  | { op: "revoke_tool"; capability_ref: string }
  | { op: "require_approval_for"; capability_ref: string }
  /** Clears an AUTHOR-added requirement only. One that comes from the
   *  capability's own safety metadata is not clearable — the UI renders those
   *  as fixed rather than offering a switch this op would not honour. */
  | { op: "clear_approval_for"; capability_ref: string }
  | {
      op: "set_limits"
      max_steps?: number
      max_spend_usd?: number
      deadline_sec?: number
      approval_timeout_sec?: number
    }
  | { op: "set_output_shape"; output_schema: Record<string, unknown> }
  | {
      // Declares an input that does not exist yet — what a copy of a workflow
      // needs before `set_workflow_input` can write into it. Cards pass it
      // through untouched; only `set_workflow_input` carries an answer.
      op: "declare_workflow_input"
      name: string
      type?: string
      kind?: "scalar" | "object" | "artifact" | null
      required?: boolean
      label?: string | null
      description?: string | null
      default?: unknown
    }

export type WorkflowOperationsRequest = {
  workflow_id?: string | null
  template_id?: string | null
  name?: string | null
  base_version_id?: string | null
  client_request_id: string
  dry_run?: boolean
  operations: WorkflowOperation[]
}

export type Problem = { step_id: string; field: string; code: string; message: string }

export type WorkflowOperationsResponse = {
  status: "applied" | "preview" | "rejected" | "conflict"
  created: boolean
  workflow_id: string | null
  version_id: string | null
  current_version_id: string | null
  workflow_json: Record<string, unknown>
  changes: { index: number; op: string; label: string }[]
  /** Outstanding values as chat-card clarification items (same shape everywhere). */
  missing: ClarificationItem[]
  problems: Problem[]
}

/** POST /api/v1/workflow-orchestration/workflows/operations */
export async function runWorkflowOperations(
  body: WorkflowOperationsRequest,
): Promise<WorkflowOperationsResponse> {
  return apiPost<WorkflowOperationsResponse>(`${BASE}/workflows/operations`, body)
}

/** Which ops belong to the agent grammar — the one place that decides, so the
 *  endpoint choice below and the local reducer can never disagree. */
const AGENT_OPS: ReadonlySet<string> = new Set([
  "set_instructions",
  "grant_tool",
  "revoke_tool",
  "require_approval_for",
  "clear_approval_for",
  "set_limits",
  "set_output_shape",
])

export function isAgentOperation(op: WorkflowOperation): boolean {
  return AGENT_OPS.has(op.op)
}

/**
 * POST /api/v1/workflow-orchestration/agent-workflows/{id}/operations
 *
 * A SEPARATE endpoint from `/workflows/operations` — same request and response
 * shape, different grammar behind it. Behind one function on purpose: the path
 * is still being settled server-side, and this is the only line that has to
 * move if it lands somewhere else.
 *
 * The id is in the PATH, so unlike the workflow endpoint there is no create
 * form — an agent workflow already exists by the time its stage is on screen.
 */
export async function runAgentWorkflowOperations(
  workflowId: string,
  body: Omit<WorkflowOperationsRequest, "workflow_id" | "template_id">,
): Promise<WorkflowOperationsResponse> {
  return apiPost<WorkflowOperationsResponse>(
    `${BASE}/agent-workflows/${encodeURIComponent(workflowId)}/operations`,
    body,
  )
}
