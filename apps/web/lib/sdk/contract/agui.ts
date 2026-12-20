/**
 * The v1 chat wire contract — plain AG-UI plus the two cards the backend authors.
 *
 * Only what conversation_service_v1 actually emits. No `seq`, no `gen_id`, no
 * `RUN_CANCELLED`, no card ids: those existed for the old two-connection
 * transport (replay cursor, barge-in fence, supersede terminal). v1 needs none
 * of them — one POST is one turn, the response body is that turn's whole
 * stream, and it closes when the turn ends.
 *
 * Standard AG-UI events are typed only as far as we fold them; the two CUSTOM
 * payloads are typed carefully because they're OUR contract with
 * chat_engine/agui_stream.py. Names match @ag-ui/core's EventType verbatim, so
 * moving to an official AG-UI runtime later is a transport swap, not a rewrite.
 *
 * (The run/workflow plane still speaks the older extended contract in
 * ./events.ts and converges here when it migrates.)
 */

/** Every frame carries `type`; which other fields are present depends on it. */
export interface AguiEvent {
  type: string
  /** TEXT_MESSAGE_* / REASONING_MESSAGE_* */
  messageId?: string
  delta?: string
  /** TOOL_CALL_* */
  toolCallId?: string
  toolCallName?: string
  content?: unknown
  /** RUN_ERROR */
  message?: string
  /** CUSTOM */
  name?: string
  value?: unknown
}

/** Parse one SSE frame; null when it isn't a usable event. */
export function asAguiEvent(value: unknown): AguiEvent | null {
  if (!isRecord(value) || typeof value.type !== "string") return null
  return value as unknown as AguiEvent
}

// ── CUSTOM: progress ─────────────────────────────────────────────────────────

/**
 * A stage the turn passes through — mirrors agui_stream.py::ProgressStep.
 * Machine keys; the labels below are ours, so wording changes never touch the
 * wire. A turn reports only the stages it actually runs (an information turn
 * never shows `saving_draft`).
 */
export type ProgressStep =
  | "understanding_request"
  | "finding_capabilities"
  | "creating_plan"
  | "awaiting_approval"
  | "building_workflow"
  | "validating_workflow"
  | "running_workflow"
  | "gathering_information"
  // legacy keys — old persisted turns may still carry them
  | "authoring_workflow"
  | "saving_draft"

export type ProgressStatus = "active" | "done" | "needs_info"

/** Human labels. Present tense while active; the card handles past tense. */
// Plain words, in the user's world — the same line reads right for a workflow
// and for a part of an app ("Building it", never "Building your workflow").
export const PROGRESS_LABELS: Record<ProgressStep, string> = {
  understanding_request: "Reading what you asked for",
  finding_capabilities: "Finding the right connections",
  creating_plan: "Drawing up the plan",
  awaiting_approval: "Waiting for your go-ahead",
  building_workflow: "Building it",
  validating_workflow: "Checking it all fits",
  running_workflow: "Running it",
  gathering_information: "Looking that up",
  // legacy
  authoring_workflow: "Building it",
  saving_draft: "Saving it",
}

/**
 * The stage order per route, so the card can show what's still ahead instead of
 * only what has happened. Keyed by the route stage; `understanding_request`
 * opens every turn.
 */
export const PROGRESS_SEQUENCE: Record<string, ProgressStep[]> = {
  // Propose turn: ends at the user's review. "Not supported" exits right
  // after finding_capabilities as a plain message — the later stages simply
  // never arrive, and settling trims them.
  finding_capabilities: [
    "understanding_request",
    "finding_capabilities",
    "creating_plan",
    "awaiting_approval",
  ],
  // Approve turn: the one write, then the fit check.
  building_workflow: ["building_workflow", "validating_workflow"],
  running_workflow: ["understanding_request", "running_workflow"],
  gathering_information: ["understanding_request", "gathering_information"],
}

/** `CUSTOM{name:"progress"}` — live only, never persisted. */
export interface ProgressValue {
  step: ProgressStep
  status: ProgressStatus
}

export function asProgressValue(value: unknown): ProgressValue | null {
  if (!isRecord(value)) return null
  const { step, status } = value
  if (typeof step !== "string" || typeof status !== "string") return null
  if (!(step in PROGRESS_LABELS)) return null
  return { step, status } as ProgressValue
}

// ── CUSTOM: suggestions ──────────────────────────────────────────────────────

/**
 * One next-step chip. `prompt` is both the label and the message it sends.
 *
 * `metadata` is opaque here — whatever the backend attached (a workflow_id, a
 * run_id) so the next turn doesn't have to ask for it. It goes back verbatim on
 * the turn the chip starts; nothing on the frontend reads inside it.
 */
export interface SuggestionItem {
  id: string
  prompt: string
  metadata: Record<string, unknown>
}

/** `CUSTOM{name:"suggestions"}` — chips for the reply just rendered. */
export function asSuggestions(value: unknown): SuggestionItem[] | null {
  if (!isRecord(value) || !Array.isArray(value.items)) return null
  const items = value.items.filter(isRecord).map(
    (item, index): SuggestionItem => ({
      id: `sg_${index}`,
      prompt: String(item.prompt ?? ""),
      metadata: isRecord(item.metadata) ? item.metadata : {},
    }),
  )
  return items.filter((item) => item.prompt)
}

// ── CUSTOM: clarification ────────────────────────────────────────────────────

// The interaction vocabulary moved to its own contract module — the one FE
// home shared by chat and the building UI. Re-exported here so existing
// imports keep working.
export type { ClarificationItem, ClarificationType } from "./interactions"
import type { ClarificationItem } from "./interactions"

// ── CUSTOM: open_panel ───────────────────────────────────────────────────────

/** `CUSTOM{name:"open_panel"}` — a workflow was authored this turn; show it.
 *  Sent by the backend rather than derived from progress, which is cleared at
 *  RUN_FINISHED — exactly when the workflow becomes ready to display. */
export interface OpenPanelValue {
  panel: "workflow"
  workflow_id: string
  /** The draft version to render, so a later turn can't show an older one. */
  version_id: string | null
}

export function asOpenPanelValue(value: unknown): OpenPanelValue | null {
  if (!isRecord(value) || value.panel !== "workflow") return null
  const workflowId = value.workflow_id
  if (typeof workflowId !== "string" || !workflowId) return null
  return {
    panel: "workflow",
    workflow_id: workflowId,
    version_id: typeof value.version_id === "string" ? value.version_id : null,
  }
}

// ── CUSTOM: layout ───────────────────────────────────────────────────────────

/** One RFC 6902 line of a screen. `replace ""` starts an empty page. */
export interface LayoutPatch {
  op: "add" | "replace"
  path: string
  value?: unknown
}

/**
 * `CUSTOM{name:"layout"}` — a section's screen as it was just composed, cut
 * into lines so the framed app can show it being put together. Live only: the
 * saved spec is the truth and takes over when the turn ends.
 */
export interface LayoutValue {
  app_id: string
  section: string
  patches: LayoutPatch[]
}

export function asLayoutValue(value: unknown): LayoutValue | null {
  if (!isRecord(value) || !Array.isArray(value.patches)) return null
  const section = typeof value.section === "string" ? value.section : ""
  if (!section) return null
  const patches = value.patches.filter(isRecord).map((patch): LayoutPatch => ({
    op: patch.op === "replace" ? "replace" : "add",
    path: String(patch.path ?? ""),
    value: patch.value,
  }))
  return patches.length
    ? { app_id: typeof value.app_id === "string" ? value.app_id : "", section, patches }
    : null
}

/** `CUSTOM{name:"interaction"}` — the clarification card. Persisted inside an
 *  assistant message whose own id IS the card's identity (v1 has no card id). */
export interface ClarificationValue {
  kind: "clarification"
  items: ClarificationItem[]
}

/**
 * `CUSTOM{name:"interaction", kind:"execution"}` — a lifecycle action offered as
 * a button.
 *
 * Three fields on purpose. Whether the workflow is live, whether it can publish
 * at all, and which confirmation to show are decided when the button is clicked,
 * from current data — a card can sit in the scrollback long after any of that
 * changed. `version_id` pins what publishing would deploy.
 */
export interface ExecutionValue {
  kind: "execution"
  action: "publish" | "run"
  workflow_id: string
  version_id: string | null
}

export function asExecutionValue(value: unknown): ExecutionValue | null {
  if (!isRecord(value) || value.kind !== "execution") return null
  const workflowId = value.workflow_id
  if (typeof workflowId !== "string" || !workflowId) return null
  return {
    kind: "execution",
    action: value.action === "run" ? "run" : "publish",
    workflow_id: workflowId,
    version_id: typeof value.version_id === "string" ? value.version_id : null,
  }
}

/** Normalizes each item so the renderer never has to defend against partials. */
export function asClarificationValue(value: unknown): ClarificationValue | null {
  if (!isRecord(value) || value.kind !== "clarification") return null
  if (!Array.isArray(value.items)) return null
  const items = value.items.filter(isRecord).map(
    (item): ClarificationItem => ({
      key: String(item.key ?? ""),
      question: String(item.question ?? ""),
      clarification_type:
        item.clarification_type === "approval" || item.clarification_type === "connection"
          ? item.clarification_type
          : "general",
      input_type:
        item.input_type === "dropdown" ||
        item.input_type === "combobox" ||
        item.input_type === "multi_select"
          ? item.input_type
          : "text_input",
      options: Array.isArray(item.options) ? item.options.map(String) : [],
      value_type:
        item.value_type === "number" ||
        item.value_type === "integer" ||
        item.value_type === "boolean" ||
        item.value_type === "array" ||
        item.value_type === "object"
          ? item.value_type
          : "string",
      default: typeof item.default === "string" ? item.default : null,
      required: item.required !== false,
      severity: item.severity === "destructive" ? "destructive" : "normal",
      resolve_at:
        item.resolve_at === "provisioning" || item.resolve_at === "runtime"
          ? item.resolve_at
          : "authoring",
      section: typeof item.section === "string" && item.section ? item.section : null,
    }),
  )
  return items.length > 0 ? { kind: "clarification", items } : null
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value)
}
