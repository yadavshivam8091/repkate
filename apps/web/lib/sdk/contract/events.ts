/**
 * The typed event stream the backend emits over SSE.
 *
 * Two halves ride the SAME per-session stream:
 *   - workflow-state events (RUN / STEP / STATE) drive the live graph + trace tree;
 *   - chat-text events (TEXT_MESSAGE) drive Priya's streaming reply.
 * Every event carries a monotonic `seq` (resumable via Last-Event-ID). Assistant-text
 * and run frames additionally carry a `gen_id` — a per-session monotonic generation id
 * minted once per assistant turn — which is the fence for mid-stream user interruption
 * (barge-in): the client drops any delta whose `gen_id` !== the active generation.
 *
 * PROTOCOL — AG-UI + extensions: the event NAMES below match the AG-UI protocol
 * verbatim (@ag-ui/core's EventType: TEXT_MESSAGE_*, REASONING_MESSAGE_*, RUN_*,
 * STATE_*, STEP_*, TOOL_CALL_*, MESSAGES_SNAPSHOT, CUSTOM) — keep them in sync for
 * ecosystem interop. We decode them with our own reducer rather than depend on
 * @ag-ui/client, because we carry three RepKate extensions AG-UI's strict schemas
 * reject: `gen_id` (barge-in fence), `seq` (durable replay), and `RUN_CANCELLED`
 * (supersede terminal). This is the same custom-store-over-typed-SSE pattern Claude,
 * ChatGPT, Codex, and Manus use.
 */

import type { NodeStatus, WorkflowJson } from "./workflow-json"

/** RFC-6902 JSON Patch operation (carried by STATE_DELTA). */
export interface JsonPatchOp {
  op: "add" | "remove" | "replace" | "move" | "copy" | "test"
  path: string
  value?: unknown
  from?: string
}

/** Why an assistant turn ended. `interrupt` => the turn was cut short (see InterruptCause). */
export type FinishReason = "stop" | "tool_call" | "interrupt"

/** Distinguishes a user barge-in from an agent HITL pause when finishReason="interrupt". */
export type InterruptCause =
  | "user_barge_in"
  | "agent_hitl"
  | "natural_stop"
  | "worker_lost"

/** Why a run terminated via RUN_CANCELLED (always populated by the backend). */
export type CancelReason =
  | "superseded_by_user"
  | "edit_superseded"
  | "user_stop"
  | "hitl_ttl_expired"

export type ChatMessageStatus = "streaming" | "complete" | "interrupted"

interface BaseEvent {
  seq: number
  /**
   * Per-session monotonic generation id, minted once per assistant turn. Present on
   * assistant-text + run frames; absent on pure state snapshots. THE barge-in fence:
   * the client folds a delta only when `gen_id === activeGenId`.
   */
  gen_id?: number
  runId?: string
  ref_id?: string
  workflow_id?: string
}

export type OrchestrationOperation = "create" | "edit" | "publish"

export interface RunStartedEvent extends BaseEvent {
  type: "RUN_STARTED"
  runId: string
  operation?: OrchestrationOperation
}
export interface RunFinishedEvent extends BaseEvent {
  type: "RUN_FINISHED"
  runId: string
  operation?: OrchestrationOperation
}
export interface RunErrorEvent extends BaseEvent {
  type: "RUN_ERROR"
  message: string
  operation?: OrchestrationOperation
}
export interface StepStartedEvent extends BaseEvent {
  type: "STEP_STARTED"
  stepName: string
  detail?: string | null
  operation?: OrchestrationOperation
}
export interface StepFinishedEvent extends BaseEvent {
  type: "STEP_FINISHED"
  stepName: string
  detail?: string | null
  status?: NodeStatus
  operation?: OrchestrationOperation
}
export interface StepErrorEvent extends BaseEvent {
  type: "STEP_ERROR"
  stepName: string
  message: string
  operation?: OrchestrationOperation
}
/** Full workflow_json document — the initial sync of the shared state. The wire
 *  field is `snapshot` (AG-UI STATE_SNAPSHOT standard), NOT `state`. */
export interface StateSnapshotEvent extends BaseEvent {
  type: "STATE_SNAPSHOT"
  snapshot: WorkflowJson
}
/** Incremental change to the shared workflow_json (applied via JSON Patch). */
export interface StateDeltaEvent extends BaseEvent {
  type: "STATE_DELTA"
  delta: JsonPatchOp[]
}
/** A run terminated by cancellation — barge-in supersede, edit, explicit stop, or gate TTL. */
export interface RunCancelledEvent extends BaseEvent {
  type: "RUN_CANCELLED"
  runId: string
  reason: CancelReason
  operation?: OrchestrationOperation
}

/** Start of an assistant text turn. Sets the active generation for the fence. */
export interface TextMessageStartEvent extends BaseEvent {
  type: "TEXT_MESSAGE_START"
  messageId: string
  role: "assistant" | "user"
}
/** One streamed text chunk. Folded only when `gen_id === activeGenId` (the fence). */
export interface TextMessageContentEvent extends BaseEvent {
  type: "TEXT_MESSAGE_CONTENT"
  messageId: string
  delta: string
}
/** Seals an assistant text turn. `interrupt` + `interrupt_cause` => cut short by barge-in/HITL. */
export interface TextMessageEndEvent extends BaseEvent {
  type: "TEXT_MESSAGE_END"
  messageId: string
  finishReason: FinishReason
  interrupt_cause?: InterruptCause
}

/** One message in a MESSAGES_SNAPSHOT — the server's authoritative view of a turn. */
export interface ChatSnapshotMessage {
  id: string
  role: "assistant" | "user"
  content: string
  parts?: Array<Record<string, unknown>>
  status: ChatMessageStatus
  stop_reason?: string | null
  /** Echoes the client `optimistic_id` so an optimistic user bubble can be reconciled. */
  optimistic_id?: string | null
  /** The generation this message belongs to — used to reassociate reasoning/tool blocks
   *  after a reload (the SSE replays frames with gen_ids that must match the message). */
  gen_id?: number | null
}
/** Authoritative message list — source of truth on reconnect / after a supersede seal. */
export interface MessagesSnapshotEvent extends BaseEvent {
  type: "MESSAGES_SNAPSHOT"
  messages: ChatSnapshotMessage[]
}

/** Start of a reasoning/thinking block — streams like text but renders collapsed. */
export interface ReasoningMessageStartEvent extends BaseEvent {
  type: "REASONING_MESSAGE_START"
  messageId: string
}
/** One streamed reasoning chunk (live-only; folded behind the same `gen_id` fence). */
export interface ReasoningMessageContentEvent extends BaseEvent {
  type: "REASONING_MESSAGE_CONTENT"
  messageId: string
  delta: string
}
/** Seals a reasoning block; `summary` is the one-line shown when collapsed. */
export interface ReasoningMessageEndEvent extends BaseEvent {
  type: "REASONING_MESSAGE_END"
  messageId: string
  summary?: string | null
}

/** Agent invoked a tool. `toolCallId` correlates START/ARGS/END/RESULT. */
export interface ToolCallStartEvent extends BaseEvent {
  type: "TOOL_CALL_START"
  toolCallId: string
  toolCallName: string
}
/** Streamed JSON-arg fragment for an in-flight tool call. */
export interface ToolCallArgsEvent extends BaseEvent {
  type: "TOOL_CALL_ARGS"
  toolCallId: string
  delta: string
}
/** The tool call's arguments are complete (the tool may still be executing). */
export interface ToolCallEndEvent extends BaseEvent {
  type: "TOOL_CALL_END"
  toolCallId: string
}
/** The tool finished executing; `content` is its result. */
export interface ToolCallResultEvent extends BaseEvent {
  type: "TOOL_CALL_RESULT"
  toolCallId: string
  content: unknown
}

/** HITL gate kinds Priya can raise mid-turn. */
export type InteractionKind = "approval" | "otp" | "credential" | "input"
export interface InteractionField {
  name: string
  label: string
  type: string
  required?: boolean
  options?: { value: string; label: string }[]
}
export interface InteractionOption {
  id: string
  label: string
  style?: "primary" | "destructive" | "secondary"
  value?: Record<string, unknown>
}
export interface WorkflowChangeItem {
  operation: "add" | "remove" | "replace" | "move" | "copy" | "test"
  path: string
  label: string
  before: unknown
  after: unknown
}
export interface WorkflowChangeSet {
  summary: string
  changes: WorkflowChangeItem[]
}
/** Payload of a `CUSTOM{name:"interaction"}` frame — drives the gate cards. */
export interface InteractionValue {
  interaction_id: string
  kind: InteractionKind
  /** The gate's original, pre-normalization kind (e.g. "connect_ref") when it
   *  doesn't map to a stable InteractionKind — lets a card body special-case a
   *  gate shape without widening the stable `kind` union. */
  legacy_kind?: string
  title: string
  prompt: string
  fields?: InteractionField[]
  options?: InteractionOption[]
  risk_level?: "low" | "medium" | "high"
  status?: "pending" | "answered"
  response?: Record<string, unknown>
  response_text?: string
  tool_call?: {
    id: string
    name: string
    args: unknown
  }
  /** Exact persisted edit preview. The approved workflow revision is derived from
   * this same change set, so the card never describes a different LLM result. */
  change_set?: WorkflowChangeSet
  /** Stable key identifying a recurring decision (e.g. "install"). A newer gate
   *  with the same key supersedes an earlier unanswered one, so only the latest
   *  iteration's card stays live. */
  decision?: string
  /** Where the answer routes on the backend ("orchestration" | "deploy"). The FE
   *  doesn't branch on this; it's carried for the backend's submit routing. */
  resume_target?: string
}

/** One next-step chip; `prompt` is sent if tapped. */
export interface SuggestionItem {
  id: string
  title: string
  prompt: string
}

/** Escape hatch — `interaction`, `suggestions`, `turn_queued`, `barge_in_options`, etc.
 * Named `CustomStreamEvent` to avoid clashing with the DOM `CustomEvent` global. */
export interface CustomStreamEvent extends BaseEvent {
  type: "CUSTOM"
  name: string
  value: unknown
}

export type WorkflowEvent =
  | RunStartedEvent
  | RunFinishedEvent
  | RunErrorEvent
  | RunCancelledEvent
  | StepStartedEvent
  | StepFinishedEvent
  | StepErrorEvent
  | StateSnapshotEvent
  | StateDeltaEvent
  | TextMessageStartEvent
  | TextMessageContentEvent
  | TextMessageEndEvent
  | ReasoningMessageStartEvent
  | ReasoningMessageContentEvent
  | ReasoningMessageEndEvent
  | ToolCallStartEvent
  | ToolCallArgsEvent
  | ToolCallEndEvent
  | ToolCallResultEvent
  | MessagesSnapshotEvent
  | CustomStreamEvent
