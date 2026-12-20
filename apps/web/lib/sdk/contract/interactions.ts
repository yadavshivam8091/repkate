/**
 * The interaction contract — the ONE FE home for everything a surface asks the
 * user. Mirrors `repkate_backend/shared/interactions/` field for field.
 *
 * Two surfaces render these cards from two sources:
 *   · chat        — AG-UI CUSTOM{name:"interaction"} events / persisted parts
 *   · building UI — `POST /workflows/operations` responses (changes + missing)
 * Both must go through these types; nothing card-shaped is declared elsewhere.
 */

import type { WorkflowOperation } from "@/lib/api/workflow-operations"

// ── ClarificationItem (mirrors shared/interactions/items.py) ────────────────

export type ClarificationType = "general" | "approval" | "connection"

export type ClarificationInputType =
  | "text_input"
  | "dropdown"
  | "combobox"
  | "multi_select"

/** One value the user must supply. */
export interface ClarificationItem {
  /** Stable answer key — for plan cards: `${step_id}.${field}`. */
  key: string
  question: string
  /** Which card body answers this — declared by the backend, never inferred. */
  clarification_type: ClarificationType
  /** Only meaningful for "general". `combobox` offers `options` but accepts the
   *  user's own value; `multi_select` answers with a list. */
  input_type: ClarificationInputType
  /** For dropdown / combobox / multi_select. */
  options: string[]
  /** The JSON type the ANSWER must be, from the schema of the field being
   *  filled. Independent of `input_type`, which is only the widget: a
   *  comma-separated text box is how a person answers an `array`.
   *
   *  Sending a string for an `array` field gets the whole plan rejected
   *  ("'42' is not of type 'array'"), which is exactly what used to happen —
   *  the type was known server-side and never travelled. */
  value_type: "string" | "number" | "integer" | "boolean" | "array" | "object"
  /** Prefilled value the user can accept or edit. Null when we shouldn't guess. */
  default: string | null
  required: boolean
  /** "destructive" when saying yes stops or replaces something already live. */
  severity: "normal" | "destructive"
  /** Informational only — nothing client-side enforces it today. */
  resolve_at: "authoring" | "provisioning" | "runtime"
  /** Groups fields per step (the step id) so a card spanning several
   *  capabilities renders one section each. Null → ungrouped. */
  section: string | null
}

// ── Interaction payloads (mirrors shared/interactions/cards.py) ─────────────

export type InteractionKind = "clarification" | "plan_approval" | "execution"

export interface ClarificationInteraction {
  kind: "clarification"
  items: ClarificationItem[]
}

/** One row of the plan summary strip. */
export interface PlanChange {
  index: number
  op: string
  label: string
  /** An APP plan's change is a PART (kind "part"): what the pane draws as the
   *  plan's map — the part, what it touches, and for a section what a row is
   *  and where its records live. */
  kind?: string
  name?: string
  part_kind?: "workflow" | "agent"
  does?: string
  uses?: string[]
  section?: boolean
  entity?: string
  arrives?: string
  keeps?: string
  /** Written onto the persisted card as the build moves — the card the
   *  person pressed Build on becomes the build's checklist. */
  status?: "building" | "built" | "skipped"
}

/** The artifact a plan writes — a workflow (id null = one being created) or the
 *  app itself; "part" is an app plan's next part, offered before it is built.
 *  On every new card; older persisted cards may lack it. */
export interface PlanTarget {
  kind: "workflow" | "app" | "part"
  id: string | null
}

/** A proposed operations batch awaiting approve/deny — the plan card. */
export interface PlanApprovalInteraction {
  kind: "plan_approval"
  /** The paused tool call the resume answers. */
  tool_call_id: string
  /** The batch as proposed — card answers are folded into these and sent back. */
  operations: WorkflowOperation[]
  changes: PlanChange[]
  /** The questions (validator-derived), sectioned per step. */
  missing: ClarificationItem[]
  target?: PlanTarget
}

export interface ExecutionInteraction {
  kind: "execution"
  action: "publish" | "run"
  workflow_id: string
  version_id: string | null
}

export type Interaction =
  | ClarificationInteraction
  | PlanApprovalInteraction
  | ExecutionInteraction

/** A persisted interaction part's lifecycle. `pending` is the only state the
 *  user can still act on; everything else renders inert in scrollback. */
export type InteractionStatus = "pending" | "answered" | "declined" | "superseded"

// ── The resume contract (what answering a plan card sends) ──────────────────

/**
 * Rides `forwardedProps.card_response` on the next chat submit. The card's
 * answers are ALREADY folded into `operations` by the frontend — the backend
 * passes them verbatim to the paused tool via ToolApproved(override_args).
 */
export interface CardResponse {
  tool_call_id: string
  approved: boolean
  /** Required when approved: the operations with every card edit applied. */
  operations?: WorkflowOperation[]
  /** Optional context when declined ("user cancelled", "changed my mind"). */
  reason?: string
}

// ── View model (FE-derived, deterministic — no model involved) ──────────────

/** Layout template for a section. Detection is data-driven and falls back to
 *  "generic", so an unknown capability always renders, just plainly. */
export type Archetype = "message" | "email" | "record" | "trigger" | "generic"

/** How a field renders and what badge it carries. */
export type FieldState =
  | "required_empty" // validator question — amber, must answer
  | "ai_draft"       // model-filled — editable, teal ✎ AI pill
  | "user_stated"    // came from the user's own words — prefilled, "you" pill

export type FieldWidget = "text" | "select" | "combobox" | "multi_select" | "connect"

export interface PlanField {
  /** Answer key: `${sectionId}.${name}`. */
  key: string
  name: string
  label: string
  state: FieldState
  widget: FieldWidget
  options: string[]
  /** Current value (op input / item default). Multi-select values are arrays. */
  value: unknown
  question: string | null
}

export interface PlanSection {
  /** The step id operations target (derived slug for new steps). */
  id: string
  title: string
  /** Provider slug from the capability ref (`connector.slack.x` → "slack") —
   *  the icon-registry key. */
  provider: string
  capabilityRef: string
  role: "trigger" | "step" | "workflow"
  archetype: Archetype
  /** Ordered: archetype decides (destination before content), then schema order. */
  fields: PlanField[]
}

// ── Deterministic helpers (shared by chat card + building UI) ────────────────

/** Provider slug for the icon registry: `connector.gmail.send_email` → "gmail". */
export function providerOf(capabilityRef: string): string {
  const parts = capabilityRef.split(".")
  return parts.length > 1 ? parts[1] : parts[0]
}


/** Widget pick — entirely from the backend-declared item, never inferred. */
export function widgetFor(item: ClarificationItem): FieldWidget {
  if (item.clarification_type === "connection") return "connect"
  switch (item.input_type) {
    case "dropdown":
      return "select"
    case "combobox":
      return "combobox"
    case "multi_select":
      return "multi_select"
    default:
      return "text"
  }
}

// ── Parsing (single entry point for events AND persisted parts) ─────────────

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null
}

function isPlanTarget(value: unknown): value is PlanTarget {
  return (
    isRecord(value) &&
    (value.kind === "workflow" || value.kind === "app" || value.kind === "part") &&
    (typeof value.id === "string" || value.id === null)
  )
}

/** Narrow an unknown `interaction` body (event value or persisted part) to the
 *  typed union. Returns null on anything unrecognized — callers skip, never throw. */
export function asInteraction(value: unknown): Interaction | null {
  if (!isRecord(value)) return null
  switch (value.kind) {
    case "clarification":
      return Array.isArray(value.items)
        ? { kind: "clarification", items: value.items as ClarificationItem[] }
        : null
    case "plan_approval":
      return typeof value.tool_call_id === "string"
        ? {
            kind: "plan_approval",
            tool_call_id: value.tool_call_id,
            operations: (value.operations as WorkflowOperation[]) ?? [],
            changes: (value.changes as PlanChange[]) ?? [],
            missing: (value.missing as ClarificationItem[]) ?? [],
            // The card's target was being dropped here, so every plan looked
            // like a bound-workflow plan — an APP plan drew the step editor.
            ...(isPlanTarget(value.target) ? { target: value.target } : {}),
          }
        : null
    case "execution":
      return typeof value.workflow_id === "string"
        ? {
            kind: "execution",
            action: value.action === "run" ? "run" : "publish",
            workflow_id: value.workflow_id,
            version_id: typeof value.version_id === "string" ? value.version_id : null,
          }
        : null
    default:
      return null
  }
}
