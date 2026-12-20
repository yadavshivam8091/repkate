/**
 * Frontend mirror of the backend (FastAPI) API contract.
 *
 * Field names match the Pydantic `*Out` schemas exactly (snake_case) so the
 * typed client can pass responses straight through. Keep this file in sync with
 * `repkate-platform-backend/.../*_schemas.py`.
 */

// --- Templates (workflow_metadata_service/workflow_templates) ---------------

/**
 * `TemplateCategory` — open enum: the known V1 domains plus any future string the
 * backend sends (so the card can still resolve a style/fallback). The card's
 * category-accent map keys off this.
 */
export type TemplateCategory =
  | "gst"
  | "tax"
  | "banking"
  | "payroll"
  | "marketplace"
  | "utility"
  | (string & {})

/** `TemplateVersionOut` — GET /api/v1/templates/{id}/versions */
export type TemplateVersionOut = {
  id: string
  template_id: string
  version: string
  changelog: string | null
  is_latest: boolean
  portal_pack_id: string | null
  created_at: string
}

// --- Workflows (workflow_metadata_service) ----------------------------------

/** `WorkflowStatus` enum */
export type WorkflowStatus = "active" | "paused" | "archived"

/** `WorkflowOut` — GET/POST /api/v1/workflows */
export type WorkflowOut = {
  id: string
  account_id: string
  template_id: string
  template_version_id: string
  name: string
  status: WorkflowStatus
  is_default: boolean
  config: Record<string, unknown> | null
  created_at: string
  updated_at: string
}

/** Body for POST /api/v1/workflows */
export type CreateWorkflowRequest = {
  template_id: string
  template_version_id?: string | null
  name?: string | null
  config?: Record<string, unknown> | null
}

// --- Shared pagination wrapper (common/pagination.Page) ----------------------

export type Page<T> = {
  items: T[]
  next_cursor: string | null
  /** Total matching rows, when the endpoint can afford the COUNT. Absent on
   *  endpoints that cannot — a keyset cursor derives no total — so treat
   *  undefined as "unknown", never as zero. */
  total?: number | null
}

// --- Run / step status enums (common/enums.py) ------------------------------

export type RunStatus =
  | "queued"
  | "assigned"
  | "running"
  | "waiting_for_user"
  | "retrying"
  | "completed"
  | "failed"
  | "cancelled"
  | "interrupted"

export type StepRunStatus =
  | "queued"
  | "running"
  | "waiting_for_user"
  | "completed"
  | "failed"
  | "cancelled"
  | "skipped"
  | "retrying"

// --- Conversations (conversation_service) -----------------------------------

export type ConversationSessionScope = "control_plane" | "workflow"

export type ConversationSessionStatus = "active" | "draft" | "archived"

export type ConversationMessageRole = "user" | "assistant" | "system"

export type ConversationMessageSourceKind = "chat" | "tool_result" | "runtime" | "system"

export type ConversationWorkflowStepStatus = "completed" | "running" | "queued"

export type ConversationSetupStageStatus = "done" | "active" | "pending"

export type ConversationSetupStageOut = {
  id: number
  title: string
  subtitle: string
  status: ConversationSetupStageStatus
  detail?: string | null
  progress?: number | null
}

export type ConversationTemplateRef = {
  id: string
  name: string
  category: string
}

export type ConversationWorkflowRef = {
  id: string
  name: string
  status: string
}

export type ConversationArtifactRef = {
  id: string
  name: string
  artifact_type: string
}

export type ConversationStepStatus = {
  label: string
  status: ConversationWorkflowStepStatus
  detail?: string | null
}

export type ConversationChoice = {
  label: string
  value: string
}

export type ConversationMessagePart =
  | { type: "text"; text: string }
  | { type: "suggestions"; items: string[] }
  | { type: "templates"; items: ConversationTemplateRef[] }
  | {
      type: "workflow_config"
      progress: number
      steps: Array<{
        label: string
        status: ConversationWorkflowStepStatus
        duration_ms?: number | null
      }>
    }
  | {
      type: "run_summary"
      run_id: string
      workflow_id: string
      workflow_name: string
      status: string
      started_at?: string | null
      completed_at?: string | null
    }
  | {
      type: "manual_action"
      interaction_id: string
      action_type: string
      prompt: Record<string, unknown>
    }
  | {
      type: "artifact_list"
      items: ConversationArtifactRef[]
    }
  | {
      type: "workflow_picker"
      items: ConversationWorkflowRef[]
      prompt: string
    }
  | {
      type: "system_event"
      event: string
      detail?: string | null
    }
  | {
      type: "setup_progress"
      stages: ConversationSetupStageOut[]
    }
  | {
      type: "task_started"
      kind: "run" | "compose"
      ref_id: string
      title: string
    }
  | {
      type: "task_progress"
      ref_id: string
      percent: number
      steps: ConversationStepStatus[]
    }
  | {
      type: "input_required"
      ref_id: string
      interaction_id: string
      prompt: string
      input_kind: "otp" | "text" | "connection" | "choice"
      options?: ConversationChoice[] | null
    }
  | {
      type: "task_completed"
      ref_id: string
      status: string
      summary?: string | null
      artifacts: ConversationArtifactRef[]
    }
  | {
      type: "error"
      message: string
      code?: string | null
    }

export type ConversationMessageOut = {
  id: string
  role: ConversationMessageRole
  created_at: string
  parts: ConversationMessagePart[]
  source_kind: ConversationMessageSourceKind
}

export type ConversationSessionOut = {
  id: string
  account_id: string
  user_id: string
  scope: ConversationSessionScope
  status: ConversationSessionStatus
  workflow_id: string | null
  origin_template_id: string | null
  title: string
  pending_action_json: Record<string, unknown> | null
  last_message_at: string | null
  created_at: string
  updated_at: string
}

export type ConversationSessionStateOut = {
  title: string
  status: string
  setup_stages: ConversationSetupStageOut[]
}

export type ConversationStreamEvent =
  | { type: "assistant_delta"; text: string }
  | { type: "assistant_message"; message: ConversationMessageOut }
  | { type: "session_state"; session_state: ConversationSessionStateOut }
  | { type: "done" }

export type ConversationBootstrapOut = {
  session: ConversationSessionOut
  messages: ConversationMessageOut[]
}
