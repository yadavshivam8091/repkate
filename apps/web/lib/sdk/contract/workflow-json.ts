/**
 * WorkflowJson — mirrors the backend contract
 * (repkate-platform-backend: workflow_api_service/schemas/workflow_json.py).
 *
 * Wire shape is mostly snake_case; only `schemaVersion`/`workflowId` are aliased
 * to camelCase by the backend (model_dump(by_alias=True)). We mirror the wire
 * exactly so the SDK parses the real payload without a transform. Normalization
 * (if ever wanted) belongs here, behind the contract boundary.
 */

export type StepKind = "browser" | "connector" | "artifact" | "human" | "extraction"
export type CapabilityCategory =
  | "connector"
  | "mcp"
  | "browser"
  | "ai_agent"
  | "agent"
  | "human"
  | "artifact"
  | "transform"
  | "logic"

/** Live status of a step/substep node in the graph, driven by STEP_* events. */
export type NodeStatus = "pending" | "running" | "succeeded" | "failed" | "skipped"

export interface WorkflowScheduler {
  cron_expression: string
  timezone: string
  input_json?: Record<string, unknown> | null
}

export interface WorkflowToolTarget {
  type: string
  name: string
  display_name?: string | null
  url?: string | null
}

export interface WorkflowSubstep {
  id: string
  name?: string | null
  type?: string | null
  connector?: string | null
  portal?: string | null
  action?: string | null
  connector_ref?: string | null
  credential_ref?: string | null
  profile_ref?: string | null
  required_refs?: string[]
  input?: Record<string, unknown>
  output?: Record<string, unknown>
}

export interface WorkflowStep {
  id: string
  category?: CapabilityCategory | null
  provider?: string | null
  action?: string | null
  capabilityRef?: string | null
  purpose?: string | null
  name?: string | null
  /** Authored values. A string may carry `{{$.path}}` reference tokens. */
  input?: Record<string, unknown>
  /** field -> JSON type, stamped from the catalog at save time. Never authored. */
  output?: Record<string, unknown>
  credential_ref?: string | null
  profile_ref?: string | null
  required_refs?: string[]
  /** map.v1 boolean tree gating this step (or driving a logic.condition step). */
  when?: Record<string, unknown> | null
  /**
   * Flow pointers. A step either continues (`next`) or branches (`then`/`else`),
   * never both. An absent pointer ends that path — so "only do X if Y" is a
   * `then` with no `else`.
   */
  next?: string | null
  then?: string | null
  else?: string | null
  skip?: boolean
  kind?: StepKind | null
  tool?: WorkflowToolTarget | null
  substeps?: WorkflowSubstep[]
}

export interface WorkflowRequirement {
  ref: string
  kind: string
  provider_ref?: string | null
  required?: boolean
  resolve_at?: "provision" | "runtime"
  label?: string | null
}

export interface WorkflowInputSpec {
  name: string
  kind?: string
  type?: string
  required?: boolean
  label?: string | null
  description?: string | null
  default?: unknown
}

/** What starts the workflow — the same {capability, input} shape as a step. */
export interface WorkflowTrigger {
  id: string
  capabilityRef: string
  input?: Record<string, unknown>
  output?: Record<string, unknown>
}

/**
 * An agent workflow's authored shape — present only when `kind` is
 * "agent_workflow", and the whole of what such a document holds. There are no
 * steps: what it does is written down, what it may touch is granted one at a
 * time, and the rest is guard rails.
 *
 * Mirrors the agent operations in `lib/api/workflow-operations.ts` one for one,
 * which is what lets a buffered edit be applied locally and still produce the
 * document the server would have produced from the same batch — the same
 * contract `pending-edits.ts` keeps for steps.
 */
export interface AgentTool {
  capability_ref: string
  name?: string | null
  /** Values the author fixed, so they are not the agent's to choose. */
  pinned_input?: Record<string, unknown>
  /**
   * The capability's OWN safety metadata says this always asks first.
   *
   * Not the same thing as an author-added requirement (`AgentSpec.approvals`):
   * `clear_approval_for` cannot clear this one, so it renders as a fact rather
   * than as a switch the user can flip and be confused by.
   */
  always_asks?: boolean
}

/** A file or note the agent may read. No operation authors these yet — they
 *  arrive with the conversation — so the card that shows them is read-only. */
export interface AgentKnowledge {
  id: string
  name: string
}

export interface AgentLimits {
  max_steps?: number | null
  max_spend_usd?: number | null
  deadline_sec?: number | null
  approval_timeout_sec?: number | null
}

export interface AgentSpec {
  instructions?: string | null
  tools?: AgentTool[]
  knowledge?: AgentKnowledge[]
  /** Capability refs the AUTHOR said to ask about — clearable, unlike a tool's
   *  own `always_asks`. */
  approvals?: string[]
  limits?: AgentLimits
  output_schema?: Record<string, unknown> | null
}

/** What kind of thing the document IS. The two share the record, the versions
 *  and the authoring turn; only the authored shape differs — and with it which
 *  centre the builder draws.
 *
 *  Carried on the workflow RECORD. The document itself no longer repeats it:
 *  `schemaVersion` says the same thing and has been required on every document
 *  ever stored, so it discriminates with nothing to stamp or migrate. */
export type WorkflowKind = "workflow" | "agent_workflow"

/** The document's own answer to "which kind?". A closed set, mirroring the
 *  backend registry (`workflow_service/kinds`). */
export type WorkflowSchemaVersion = "workflow.v1" | "agent_workflow.v1"

export const SCHEMA_VERSION_BY_KIND: Record<WorkflowKind, WorkflowSchemaVersion> = {
  workflow: "workflow.v1",
  agent_workflow: "agent_workflow.v1",
}

/** The kind a document declares. The ONE derivation — read it here, never
 *  re-decide it from the presence of `agent` or `steps`. */
export function workflowKind(doc: { schemaVersion?: string } | null | undefined): WorkflowKind {
  return doc?.schemaVersion === "agent_workflow.v1" ? "agent_workflow" : "workflow"
}

export interface WorkflowSettings {
  /** Whether a condition refuses a type mismatch or coerces it. */
  strict_types?: boolean
}

export interface WorkflowJson {
  /** The discriminator. "workflow.v1" carries `steps`, "agent_workflow.v1"
   *  carries `agent` — never both, and neither carries a `kind` field. */
  schemaVersion: WorkflowSchemaVersion
  workflowId: string
  version: string
  name?: string | null
  /** Everything an agent workflow authors. Absent on an ordinary one. */
  agent?: AgentSpec | null
  inputs?: WorkflowInputSpec[]
  /**
   * An agent workflow has NO steps — the backend document has no such field.
   * Left required here because the only thing that reads it is the canvas, and
   * the canvas is never drawn for an agent (`BuildSessionScreen` swaps the
   * centre on `workflowKind`). Narrow this the day something walks a document
   * whose kind it has not already checked.
   */
  steps: WorkflowStep[]
  requirements?: WorkflowRequirement[]
  output?: Record<string, unknown>
  settings?: WorkflowSettings
  triggers?: WorkflowTrigger[]
  scheduler?: WorkflowScheduler | null
}
