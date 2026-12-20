"use client";

/**
 * PlanCardStack — the plan, as a stack of cards. One card per step.
 *
 * A summary, then EVERY step as its own card (trigger first), then
 * "Approve & build". It is a stack again: a one-at-a-time wizard (rail with
 * "2 / 4", Back/Next) used to walk the sections, and it hid the very thing it
 * asked you to approve — you cannot tell whether a workflow is right by looking
 * at step 2 of 5 through a peephole. A plan IS a list of steps, so it reads as a
 * list of cards and the chat pane scrolls.
 *
 * Cancel declines the plan (ToolDenied).
 *
 * Card bodies are the approved v1 archetypes: message bubble, sheet-style row
 * editor for array values, quiet generic fields. Connection state rides each
 * header (per provider, from the integrations catalog — the server joins
 * account connection state).
 */

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  Bot,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  CircleDashed,
  Database,
  Loader2,
  Maximize2,
  Minus,
  Pencil,
  Table2,
  Trash2,
  Undo2,
  Workflow,
  X,
} from "lucide-react";

import type {
  CardResponse,
  ClarificationItem,
  InteractionStatus,
  PlanApprovalInteraction,
  PlanChange,
} from "@/lib/sdk/contract/interactions";
import { providerOf, widgetFor } from "@/lib/sdk/contract/interactions";
import { VariableInput } from "@/features/workflow/build-session/variable-input";
import { isAgentOperation, type WorkflowOperation } from "@/lib/api/workflow-operations";
import { getIntegrationsPage } from "@/lib/api/integrations";
import { getCapabilityDetail } from "@/lib/api/capability-detail";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { describeTrial, type PartTrial } from "@/features/apps/build/use-part-trial";
import { formatDurationSeconds } from "@/lib/format";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { ScheduleFields } from "@/components/schedule-fields";
import { DEFAULT_SCHEDULE, describeSchedule, parseCron, toCron } from "@/lib/schedule";
import { Textarea } from "@/components/ui/textarea";
import { ConnectorIcon } from "@/components/ui/connector-icon";
import { cn } from "@/lib/utils";

// ── View building (pure, deterministic) ─────────────────────────────────────

interface FieldView {
  key: string;
  name: string;
  label: string;
  state: "required_empty" | "ai_draft";
  widget: ReturnType<typeof widgetFor> | "text";
  options: string[];
  initial: string;
  /** Schema-derived question — shown as the hint under the input. */
  question: string | null;
  /** Non-string values (arrays/objects) render as the sheet/row editor. */
  structured: unknown | null;
  /** The JSON type the ANSWER must be, from the field's own schema.
   *
   *  Separate from `structured`, which is derived from a value the plan ALREADY
   *  has. A blank required field has no value to inspect — that is why it is
   *  being asked about — so before this the typed string went out as a string
   *  and an `array` field failed the whole batch with "not of type 'array'". */
  valueType: ClarificationItem["value_type"];
  /** Which operation in the proposed batch this field writes into. */
  opIndex: number;
}

interface SectionView {
  id: string;
  title: string;
  provider: string;
  capabilityRef: string;
  role: "trigger" | "step" | "agent";
  fields: FieldView[];
}

/** New step ids follow the backend's slug rule: last ref segment, `_2` on
 *  collision — good enough to group `missing[]` items against. */
/** What a part IS, in the same words the step picker offers: an app it talks
 *  to, an assistant that judges, a reshaping between steps, a condition, a
 *  pause for a person, or the setup block. The wire category ("jsonata",
 *  "report") is never the answer a reader needs. */
function partKindLabel(section: {
  role: string;
  provider: string;
  capabilityRef: string;
}): string {
  const ref = section.capabilityRef || "";
  const family = ref.split(".")[0];
  if (!ref && !section.provider) return "setup";
  if (section.role === "trigger") {
    return section.provider ? `starts it · ${section.provider}` : "starts it";
  }
  if (family === "agent") return "assistant step";
  if (family === "transform") return "reshapes data";
  if (family === "logic") return ref.includes("condition") ? "only continues if" : "waits";
  if (family === "browser") return "uses a website";
  if (family === "approval") return "asks a person";
  return section.provider ? `app · ${section.provider}` : "step";
}

function derivedStepId(capabilityRef: string): string {
  const last = capabilityRef.split(".").pop() ?? "step";
  return last.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "");
}

/** The name an agent operation's capability shows under. The op carries one for
 *  a grant; everything else names a ref only, so its last word is the reading —
 *  the same one the stage and the canvas give. */
function capabilityLabel(ref: string, name?: string | null): string {
  if (name) return name;
  const action = ref.split(".").pop() ?? "";
  const words = action.replace(/[-_]+/g, " ").trim();
  return words ? words.replace(/^\w/, (c) => c.toUpperCase()) : ref;
}

/**
 * One card per authored thing, for a plan with no steps in it.
 *
 * The same card stack, the same Approve/Cancel footer — an agent plan is still
 * a list of things you are being asked to agree to, so it reads as one. Only
 * what a card SAYS changes, because the things are different: what it does,
 * what it may reach, what it has to ask about first.
 */
function agentSection(op: WorkflowOperation, opIndex: number): SectionView | null {
  const base = { role: "agent" as const, provider: "", capabilityRef: "", fields: [] };
  switch (op.op) {
    case "set_instructions":
      return {
        ...base,
        id: "agent.instructions",
        title: "What it does",
        // Editable, like every other drafted value on a plan card: the whole
        // point of the card is that you can fix the wording before agreeing.
        fields: [
          {
            key: "agent.instructions",
            name: "instructions",
            label: "What it does",
            state: "ai_draft",
            widget: "text",
            options: [],
            initial: op.instructions,
            question: null,
            structured: null,
            valueType: "string",
            opIndex,
          },
        ],
      };
    case "grant_tool":
      return {
        ...base,
        id: `agent.grant.${op.capability_ref}`,
        title: `Can use ${capabilityLabel(op.capability_ref, op.name)}`,
        provider: providerOf(op.capability_ref),
        capabilityRef: op.capability_ref,
      };
    case "revoke_tool":
      return {
        ...base,
        id: `agent.revoke.${op.capability_ref}`,
        title: `Stops using ${capabilityLabel(op.capability_ref)}`,
        provider: providerOf(op.capability_ref),
        capabilityRef: op.capability_ref,
      };
    case "require_approval_for":
      return {
        ...base,
        id: `agent.asks.${op.capability_ref}`,
        title: `Asks you first: ${capabilityLabel(op.capability_ref)}`,
        provider: providerOf(op.capability_ref),
        capabilityRef: op.capability_ref,
      };
    case "clear_approval_for":
      return {
        ...base,
        id: `agent.stops-asking.${op.capability_ref}`,
        title: `Stops asking first: ${capabilityLabel(op.capability_ref)}`,
        provider: providerOf(op.capability_ref),
        capabilityRef: op.capability_ref,
      };
    case "set_limits":
      return { ...base, id: "agent.limits", title: "How far it can go" };
    case "set_output_shape":
      return { ...base, id: "agent.output", title: "What it hands back" };
    default:
      return null;
  }
}

function labelOf(name: string): string {
  return name.replace(/[_.]/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function buildSections(interaction: PlanApprovalInteraction): SectionView[] {
  const sections: SectionView[] = [];
  const usedIds = new Set<string>();
  const missingBySection = new Map<string, ClarificationItem[]>();
  for (const item of interaction.missing) {
    const key = item.section ?? item.key.split(".")[0] ?? "";
    missingBySection.set(key, [...(missingBySection.get(key) ?? []), item]);
  }

  // Workflow-level inputs (template setup): all `set_workflow_input` ops fold
  // into ONE "Setup" section — questions for the blanks, prefills editable.
  const setupFields: FieldView[] = [];
  interaction.operations.forEach((op, opIndex) => {
    if (op.op !== "set_workflow_input") return;
    const item = (missingBySection.get("setup") ?? []).find(
      (candidate) => candidate.key === `inputs.${op.name}`,
    );
    if (item) {
      setupFields.push({
        key: item.key,
        name: op.name,
        label: labelOf(op.name),
        state: "required_empty",
        widget: widgetFor(item),
        options: item.options,
        initial: item.default ?? "",
        question: item.question,
        structured: null,
        valueType: item.value_type,
        opIndex,
      });
    } else if (op.value !== null && op.value !== undefined && op.value !== "") {
      const value = op.value;
      const isString = typeof value === "string";
      setupFields.push({
        key: `inputs.${op.name}`,
        name: op.name,
        label: labelOf(op.name),
        state: "ai_draft",
        widget: "text",
        options: [],
        initial: isString ? value : JSON.stringify(value),
        question: null,
        structured: isString ? null : value,
        valueType: "string",
        opIndex,
      });
    }
  });
  interaction.operations.forEach((op, opIndex) => {
    if (isAgentOperation(op)) {
      const section = agentSection(op, opIndex);
      if (section) sections.push(section);
      return;
    }
    if (op.op !== "add_step" && op.op !== "add_trigger" && op.op !== "replace_step") {
      return; // rename/update ops surface via the summary line only
    }
    const capabilityRef = op.capability_ref;
    // The author's own step_id when it gave one — the `missing` keys are
    // written against it — else the backend's derived id, with its collision
    // rule: same capability twice → `x`, `x_2`.
    const declared = "step_id" in op && typeof op.step_id === "string" ? op.step_id : null;
    let id = op.op === "replace_step" ? op.step_id : (declared ?? derivedStepId(capabilityRef));
    if (op.op !== "replace_step" && !declared && usedIds.has(id)) {
      let n = 2;
      while (usedIds.has(`${id}_${n}`)) n += 1;
      id = `${id}_${n}`;
    }
    usedIds.add(id);
    const role = op.op === "add_trigger" ? "trigger" : "step";
    const fields: FieldView[] = [];
    const input = ("input" in op ? op.input : undefined) ?? {};

    // Questions first (destination before content)…
    for (const item of missingBySection.get(id) ?? []) {
      // The path INSIDE the step's input, which may be nested ("data.row" for
      // a template's `s_phone.data.row`). Folding by the last segment alone
      // wrote a top-level `row` and the save failed with "declares no input
      // field 'row'" — the live P0 on the ready-made app door.
      const name = item.key.split(".").slice(1).join(".") || item.key;
      // Answered cards persisted before missing was cleared: the op carries the
      // value, so the question would render the same field again, empty.
      const held = readPath(input, name);
      if (held !== undefined && held !== null && held !== "") continue;
      fields.push({
        key: item.key,
        name,
        label: labelOf(name.split(".").pop() ?? name),
        state: "required_empty",
        widget: widgetFor(item),
        options: item.options,
        initial: item.default ?? "",
        question: item.question,
        structured: null,
        valueType: item.value_type,
        opIndex,
      });
    }
    // …then the model's drafts, editable.
    for (const [name, value] of Object.entries(input)) {
      const isString = typeof value === "string";
      // `[9]` displays as `9`; folding re-parses, and non-JSON text stays text.
      const single =
        Array.isArray(value) && value.length === 1 && typeof value[0] !== "object"
          ? value[0]
          : null;
      fields.push({
        key: `${id}.${name}`,
        name,
        label: labelOf(name),
        state: "ai_draft",
        widget: "text",
        options: [],
        initial: isString ? value : single !== null ? String(single) : JSON.stringify(value),
        question: null,
        structured: isString ? null : value,
        valueType: "string",
        opIndex,
      });
    }

    sections.push({
      id,
      title: ("name" in op ? op.name : null) || labelOf(id),
      provider: providerOf(capabilityRef),
      capabilityRef,
      role,
      fields,
    });
  });
  // Setup comes LAST: the blanks sit next to Approve, after the walk-through.
  if (setupFields.length > 0) {
    sections.push({
      id: "setup",
      title: "Setup",
      provider: "",
      capabilityRef: "",
      role: "step",
      fields: setupFields,
    });
  }
  return sections.sort((a, b) => (a.role === b.role ? 0 : a.role === "trigger" ? -1 : 1));
}

/** Fold the edited values back into a copy of the operations. */
/** The approved plan: the proposed batch with every card edit written into it.
 *
 * What the user signs off IS what gets applied — one object, sent whole, with
 * no reconciliation against a server-side copy. `removed` sections drop out of
 * it entirely; see `approve` for why that is not always enough on its own.
 */
/** `readPath(input, "data.row")` — a nested input value, or undefined. */
function readPath(input: Record<string, unknown>, path: string): unknown {
  return path.split(".").reduce<unknown>(
    (node, key) => (node && typeof node === "object" ? (node as Record<string, unknown>)[key] : undefined),
    input,
  );
}

/** `writePath(input, "data.row", v)` sets the nested key, copying the objects on
 *  the way so the original operation is never mutated. */
function writePath(
  input: Record<string, unknown>,
  path: string,
  value: unknown,
): Record<string, unknown> {
  const keys = path.split(".");
  if (keys.length === 1) return { ...input, [path]: value };
  const [head, ...rest] = keys;
  const child = input[head];
  return {
    ...input,
    [head]: writePath(
      child && typeof child === "object" && !Array.isArray(child)
        ? { ...(child as Record<string, unknown>) }
        : {},
      rest.join("."),
      value,
    ),
  };
}

function foldAnswers(
  operations: WorkflowOperation[],
  sections: SectionView[],
  values: Record<string, string>,
  removed: string[] = [],
): WorkflowOperation[] {
  const next = operations.map((op) => ({
    ...op,
    ...("input" in op && op.input ? { input: { ...op.input } } : {}),
  }));
  for (const section of sections) {
    for (const field of section.fields) {
      const value = values[field.key];
      if (value === undefined || value === "") continue;
      const op = next[field.opIndex] as WorkflowOperation & {
        input?: Record<string, unknown>;
        value?: unknown;
      };
      // Structured values were edited as raw JSON — keep them structured.
      let parsed: unknown = value;
      if (field.structured !== null) {
        try {
          parsed = JSON.parse(value);
        } catch {
          parsed = value;
        }
        // The field held a one-element array shown unwrapped — re-wrap it.
        if (Array.isArray(field.structured) && !Array.isArray(parsed)) {
          parsed = [parsed];
        }
      } else if (field.valueType !== "string") {
        parsed = coerceToType(value, field.valueType);
      }
      if (op.op === "set_workflow_input") {
        op.value = parsed;
      } else if (op.op === "set_instructions") {
        // The only agent operation with anything to edit, and it is not an
        // `input` — it IS the operation's whole payload.
        op.instructions = String(parsed);
      } else {
        op.input = writePath({ ...(op.input ?? {}) }, field.name, parsed);
      }
    }
  }
  if (removed.length === 0) return next;
  // A dropped part leaves the batch. For a step the plan was ADDING that is the
  // whole story — it simply never gets added.
  return next.filter((op) => {
    if (op.op === "replace_step" || op.op === "update_step_input") {
      return !removed.includes(op.step_id);
    }
    if (op.op === "add_step") return !removed.includes(derivedStepId(op.capability_ref));
    return true;
  });
}

// ── Data seams (static today, live APIs later) ──────────────────────────────

/** Per-provider connection state, from the integrations catalog (the server
 *  joins account connection state into `status`). */
function useProviderConnection(provider: string) {
  return useQuery({
    queryKey: ["plan-connection", provider],
    queryFn: async () => {
      const page = await getIntegrationsPage({ search: provider, limit: 10 });
      const hit = page.items.find((item) => item.connector === provider);
      return hit
        ? { status: hit.status, ref: hit.ref }
        : { status: "not_required" as const, ref: "" };
    },
    staleTime: 60_000,
    // The "Setup" section (workflow inputs) has no provider behind it.
    enabled: provider !== "",
  });
}

/**
 * THE dynamic-options seam. Today: the static options the backend derived from
 * the schema's enum. Later: when a "list live options" endpoint exists (Slack
 * channels, workbooks, worksheets — keyed by capability_ref + field, executed
 * with the account's connection), THIS hook fetches it and nothing else in the
 * card changes — `Field` already renders whatever options it is handed.
 */
function useFieldOptions(section: SectionView, field: FieldView): string[] {
  // Later: useQuery(["field-options", section.capabilityRef, field.name], …)
  return field.options;
}

// ── Ref chips: `{{$.steps.read.output.subject}}` renders as `read › subject` ─

const REF_PATTERN = /(\{\{\$\.[^}]+\}\})/g;

function refLabel(raw: string): string {
  const path = raw.replace(/\{\{\$\.|\}\}/g, "");
  const parts = path.split(".");
  const step = parts[0] === "steps" ? parts[1] : null;
  const leaf = parts[parts.length - 1];
  return step ? `${step} › ${leaf}` : leaf;
}

function RefText({ text }: { text: string }) {
  const parts = text.split(REF_PATTERN);
  return (
    <>
      {parts.map((part, index) =>
        REF_PATTERN.test(part) ? (
          <span
            key={index}
            className="mx-0.5 rounded bg-sidebar-accent px-1 text-[11.5px] font-semibold text-sidebar-accent-foreground"
          >
            {refLabel(part)}
          </span>
        ) : (
          <span key={index}>{part}</span>
        ),
      )}
    </>
  );
}

// ── Badges + widgets ─────────────────────────────────────────────────────────

/** The reference design: required = red asterisk on the label; AI = a small
 *  sparkle chip INSIDE the input (or inline next to widget labels). */
/** The model drafted this value. It sits beside the LABEL, never inside the
 *  box — the input's right edge belongs to its own insert-data control. */
function AiChip() {
  return (
    <span className="pointer-events-none flex items-center gap-0.5 rounded-md bg-sidebar-accent px-1.5 py-0.5 text-[10px] font-bold text-sidebar-accent-foreground">
      ✦ AI
    </span>
  );
}

function FieldLabel({ field }: { field: FieldView }) {
  return (
    <div className="flex items-center gap-1.5 text-[11px] font-medium text-on-surface">
      {field.label}
      {field.state === "required_empty" ? (
        <span className="text-warning" title="Required">*</span>
      ) : null}
      {/* Beside the label, never floating inside the box: the input's right
          edge belongs to its own control (the insert-data button), and two
          things fighting for it is what made these rows look wrong. */}
      {field.state === "ai_draft" ? <AiChip /> : null}
    </div>
  );
}

function Field({
  field,
  options,
  value,
  disabled,
  onChange,
  stepNames,
}: {
  field: FieldView;
  options: string[];
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
  /** step id → the name the user reads, so a reference renders as "Read
   *  invoice rows" instead of `{{$.steps.get_rows.output.result}}`. */
  stepNames: Map<string, string>;
}) {
  const empty = field.state === "required_empty" && !value;
  return (
    <label className="flex flex-col gap-1">
      <FieldLabel field={field} />
      {/* The question sits UNDER the label, as it does on the canvas — it
          explains the field, so it reads before the box, not after it. */}
      {field.question ? (
        <span className="text-[10px] leading-relaxed text-on-surface-variant">
          {field.question}
          {field.valueType === "array" ? " One or more, comma separated." : ""}
        </span>
      ) : field.valueType === "array" ? (
        <span className="text-[10px] leading-relaxed text-on-surface-variant">
          One or more, comma separated.
        </span>
      ) : null}
      {options.length > 0 ? (
        <Select value={value} disabled={disabled} onValueChange={onChange}>
          <SelectTrigger className={cn("w-full", empty && "border-red-200 bg-red-50/60")}>
            <SelectValue placeholder={`Select ${field.label.toLowerCase()}…`} />
          </SelectTrigger>
          <SelectContent>
            {options.map((option) => (
              <SelectItem key={option} value={option}>
                {option}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : (
        // The SAME control the canvas inspector uses, so a value that carries
        // a reference reads as a named pill on both screens instead of
        // `{{$.steps.s_to.output.result}}` here and "Stop looking a week out"
        // there. It also keeps @-insert working on the card.
        <div className={cn(empty && "rounded-lg ring-1 ring-warning/50")}>
          <VariableInput
            value={value}
            variables={[]}
            stepNames={stepNames}
            multiline={field.initial.length > 80}
            disabled={disabled}
            placeholder={
              field.valueType === "array"
                ? `Enter ${field.label.toLowerCase()}, separated by commas…`
                : `Enter ${field.label.toLowerCase()}…`
            }
            onCommit={onChange}
          />
        </div>
      )}
    </label>
  );
}

// ── Schedule triggers: the schedule is chosen in words, never as cron ────────

/**
 * A `cron_expression` field, rendered as the shared plain-language picker.
 *
 * The cron never reaches the screen in either direction: `parseCron` loads the
 * value into words, `toCron` writes it back. An expression outside the picker's
 * vocabulary is shown as the sentence it means, with a way to replace it —
 * which is better than the raw field it used to fall back to.
 */
function CronField({
  field,
  value,
  disabled,
  onChange,
}: {
  field: FieldView;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const schedule = parseCron(value);
  return (
    <div className="flex flex-col gap-1">
      {/* Never the wire name: the field is `cron_expression`, and humanising
          it printed "Cron expression" above a picker built so cron is never
          shown. Say what the person is choosing. */}
      <FieldLabel field={{ ...field, label: "When it runs" }} />
      {schedule ? (
        <ScheduleFields
          schedule={schedule}
          disabled={disabled}
          onChange={(next) => onChange(toCron(next))}
        />
      ) : (
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          <span className="text-on-surface-variant">{describeSchedule(value)}</span>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onChange(toCron(DEFAULT_SCHEDULE))}
            className="text-xs text-primary hover:underline"
          >
            Choose a different schedule
          </button>
        </div>
      )}
    </div>
  );
}

/** MESSAGE archetype content field: chat-bubble preview whose text IS the value. */
function MessageBubbleField({
  field,
  value,
  disabled,
  onChange,
}: {
  field: FieldView;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const [editing, setEditing] = useState(false);
  // No content yet (a required blank, or the model left it out): there is
  // nothing to preview, so render the long compose box directly — never an
  // empty bubble, and never a one-line input for what is body copy.
  const empty = value.trim() === "";
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-1.5">
        {/* FieldLabel carries the AI chip — adding one here rendered it twice. */}
        <FieldLabel field={field} />
        {!disabled && !empty && (
          <button
            type="button"
            onClick={() => setEditing((current) => !current)}
            className="ml-auto text-on-surface-variant hover:text-on-surface"
            aria-label="Edit message"
          >
            <Pencil className="size-3.5" />
          </button>
        )}
      </div>
      {editing || empty ? (
        <Textarea
          autoFocus={editing}
          value={value}
          rows={5}
          disabled={disabled}
          placeholder={field.question ?? `Write the ${field.label.toLowerCase()}…`}
          onChange={(event) => onChange(event.target.value)}
          onBlur={() => setEditing(false)}
          className={cn(
            "resize-y text-sm",
            empty &&
              field.state === "required_empty" &&
              "border-red-200 bg-red-50/60 placeholder:text-red-300",
          )}
        />
      ) : (
        <div className="flex gap-2.5 rounded-lg border border-outline-variant bg-card p-2.5">
          <div className="grid size-8 flex-none place-items-center rounded-md bg-primary text-sm font-extrabold text-primary-foreground">
            R
          </div>
          <div className="min-w-0">
            <div className="text-xs font-bold">
              RepKate{" "}
              <span className="rounded-sm bg-muted px-1 text-[9px] font-bold text-muted-foreground">
                APP
              </span>
            </div>
            <div className="mt-0.5 break-words text-[13px]">
              <RefText text={value || "…"} />
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

/** Array values render as the row being appended — a sheet snippet, not JSON.
 *  The pencil toggles a raw editor for power users. */
function SheetRowField({
  field,
  section,
  values,
  value,
  disabled,
  onChange,
}: {
  field: FieldView;
  section: SectionView;
  values: Record<string, string>;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
}) {
  const [raw, setRaw] = useState(false);
  let cells: unknown[] = [];
  try {
    const parsed = JSON.parse(value || "[]");
    cells = Array.isArray(parsed) ? parsed.flat() : [parsed];
  } catch {
    cells = [value];
  }
  const crumbOf = (hints: string[]) => {
    for (const other of section.fields) {
      if (hints.some((hint) => other.name.toLowerCase().includes(hint))) {
        const crumb = values[other.key];
        if (crumb) return crumb;
      }
    }
    return null;
  };
  const book = crumbOf(["workbook", "spreadsheet", "base_id", "table_id", "database"]);
  const tab = crumbOf(["worksheet", "sheet_name", "sheet_id", "tab"]);
  return (
    <div className="flex flex-col gap-1">
      <div className="flex items-center gap-1.5">
        <FieldLabel field={field} />
        {!disabled && (
          <button
            type="button"
            onClick={() => setRaw((current) => !current)}
            className="ml-auto text-on-surface-variant hover:text-on-surface"
            aria-label="Edit raw value"
          >
            <Pencil className="size-3.5" />
          </button>
        )}
      </div>
      {raw ? (
        <Textarea
          autoFocus
          value={value}
          rows={3}
          className="font-mono text-xs"
          onChange={(event) => onChange(event.target.value)}
          onBlur={() => setRaw(false)}
        />
      ) : (
        <div className="overflow-hidden rounded-lg border border-outline-variant">
          <div className="flex items-center gap-2 bg-primary px-2.5 py-1.5 text-[11px] font-semibold text-primary-foreground">
            {book ?? "New row"}
            {tab ? <span className="opacity-75">› {tab}</span> : null}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-xs">
              <tbody>
                <tr>
                  <td className="w-7 border border-surface-container-high bg-sidebar-accent text-center font-extrabold text-sidebar-accent-foreground">
                    +
                  </td>
                  {cells.map((cell, index) => (
                    <td key={index} className="border border-surface-container-high px-2 py-1.5">
                      <RefText text={String(cell)} />
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

/** Field names the MESSAGE archetype renders as the bubble. */
const CONTENT_FIELDS = new Set(["text", "message", "body"]);

/** Only genuine data ROWS get the sheet widget: arrays with 2+ cells or a
 *  reference inside, on STEPS. A trigger's `[9]` hour is just a value — it
 *  renders as a plain input, not a "New row" table. */
/**
 * What the user typed, as the type the field's schema demands.
 *
 * Text is the only thing a text box can produce, so this is where "42" becomes
 * `["42"]` for a field declared `array`. Deliberately forgiving: a comma-
 * separated list is how people write a list, and JSON is how the sheet editor
 * writes one — both are accepted. Anything that cannot be converted is passed
 * through untouched, so the server's own validator still has the last word
 * rather than this guessing and hiding a real mistake.
 */
function coerceToType(value: string, type: ClarificationItem["value_type"]): unknown {
  const text = value.trim();
  if (type === "array") {
    if (text.startsWith("[")) {
      try {
        const parsed = JSON.parse(text);
        if (Array.isArray(parsed)) return parsed;
      } catch {
        // Not JSON after all — fall through to the comma split.
      }
    }
    return text
      .split(",")
      .map((entry) => entry.trim())
      .filter(Boolean);
  }
  if (type === "object") {
    try {
      const parsed = JSON.parse(text);
      if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) return parsed;
    } catch {
      /* leave it as text for the server to reject with its own words */
    }
    return value;
  }
  if (type === "number" || type === "integer") {
    const numeric = Number(text);
    if (text === "" || Number.isNaN(numeric)) return value;
    return type === "integer" ? Math.trunc(numeric) : numeric;
  }
  if (type === "boolean") {
    if (/^(true|yes|1)$/i.test(text)) return true;
    if (/^(false|no|0)$/i.test(text)) return false;
    return value;
  }
  return value;
}

function isRowLike(value: unknown): boolean {
  if (!Array.isArray(value)) return false;
  const cells = value.flat();
  return (
    cells.length >= 2 ||
    cells.some((cell) => typeof cell === "string" && cell.includes("{{$."))
  );
}
const MESSAGE_PROVIDERS = new Set(["slack", "teams", "whatsapp", "discord", "telegram"]);

// ── Section body registry ────────────────────────────────────────────────────
// `capability_class` → the component that renders the section's fields. Adding
// a class (record, file, …) is ONE registry entry — never a new branch in the
// card. Unknown/absent class falls back to the provider heuristic, then to the
// generic form.

interface SectionBodyProps {
  section: SectionView;
  values: Record<string, string>;
  disabled: boolean;
  onChange: (key: string, value: string) => void;
  /** step id → its name: a reference renders as words, not a token. */
  stepNames: Map<string, string>;
}

/** Generic form: every field plain; structurally row-like arrays still get the
 *  sheet editor (the safety net for the unclassified tail). */
function GenericSectionBody(props: SectionBodyProps) {
  const sheet = props.section.fields.filter(
    (field) => props.section.role === "step" && isRowLike(field.structured),
  );
  return <SectionFields {...props} sheetFields={sheet} bubbleFields={[]} />;
}

/** Message/email compose: content fields render as the bubble. */
function ComposeSectionBody(props: SectionBodyProps) {
  const bubble = props.section.fields.filter((field) => CONTENT_FIELDS.has(field.name));
  return <SectionFields {...props} sheetFields={[]} bubbleFields={bubble} />;
}

/** Table write: the rows field gets the sheet editor even when it holds a
 *  single reference string (a transform's output) instead of a literal array. */
function TableSectionBody(props: SectionBodyProps) {
  const sheet = props.section.fields.filter(
    (field) => isRowLike(field.structured) || field.name === "values",
  );
  return <SectionFields {...props} sheetFields={sheet} bubbleFields={[]} />;
}

const SECTION_BODIES: Record<string, (props: SectionBodyProps) => React.ReactNode> = {
  message: ComposeSectionBody,
  email: ComposeSectionBody,
  table: TableSectionBody,
  // Named explicitly so "general" is a registry entry like any other, not a
  // hole that happens to fall through. read/record/file/http/trigger have no
  // body yet and land on the same generic form.
  general: GenericSectionBody,
};

/** Catalog class → body renderer (precedence: catalog → heuristic → generic). */
function sectionBodyFor(
  capabilityClass: string | null,
  provider: string,
): (props: SectionBodyProps) => React.ReactNode {
  if (capabilityClass && SECTION_BODIES[capabilityClass]) {
    return SECTION_BODIES[capabilityClass];
  }
  if (MESSAGE_PROVIDERS.has(provider)) return ComposeSectionBody;
  return GenericSectionBody;
}

/** Shared field layout every body composes: plain fields (a schedule keeps its
 *  plain-language picker), then sheets, then bubbles. */
function SectionFields({
  section,
  values,
  disabled,
  onChange,
  sheetFields,
  bubbleFields,
  stepNames,
}: SectionBodyProps & { sheetFields: FieldView[]; bubbleFields: FieldView[] }) {
  const plainFields = section.fields.filter(
    (field) => !bubbleFields.includes(field) && !sheetFields.includes(field),
  );
  // The canvas's own split: what the user MUST answer first, the model's
  // drafts behind one line. A step with eight inputs was dumping all eight,
  // and the two the person actually had to fill were lost among them.
  const asked = plainFields.filter((field) => field.state === "required_empty");
  const drafted = plainFields.filter((field) => field.state !== "required_empty");
  const [showDrafted, setShowDrafted] = useState(false);
  const rowFor = (field: FieldView) =>
    section.role === "trigger" && field.name.toLowerCase().includes("cron") ? (
      <CronField
        key={field.key}
        field={field}
        value={values[field.key] ?? ""}
        disabled={disabled}
        onChange={(value) => onChange(field.key, value)}
      />
    ) : (
      <FieldWithOptions
        key={field.key}
        section={section}
        field={field}
        value={values[field.key] ?? ""}
        disabled={disabled}
        onChange={(value) => onChange(field.key, value)}
        stepNames={stepNames}
      />
    );
  return (
    <>
      {asked.map(rowFor)}
      {drafted.length > 0 ? (
        <div className="flex flex-col gap-2.5">
          {asked.length > 0 ? (
            <button
              type="button"
              onClick={() => setShowDrafted((open) => !open)}
              className="flex w-full items-center justify-between gap-2 text-left"
            >
              <span className="ui-label">Already filled in · {drafted.length}</span>
              <ChevronDown
                className={cn(
                  "size-3.5 text-on-surface-variant transition-transform",
                  showDrafted && "rotate-180",
                )}
              />
            </button>
          ) : null}
          {/* With nothing to answer there is nothing to hide behind: the
              drafts ARE the content of this part. */}
          {showDrafted || asked.length === 0 ? drafted.map(rowFor) : null}
        </div>
      ) : null}
      {sheetFields.map((field) => (
        <SheetRowField
          key={field.key}
          field={field}
          section={section}
          values={values}
          value={values[field.key] ?? ""}
          disabled={disabled}
          onChange={(value) => onChange(field.key, value)}
        />
      ))}
      {bubbleFields.map((field) => (
        <MessageBubbleField
          key={field.key}
          field={field}
          value={values[field.key] ?? ""}
          disabled={disabled}
          onChange={(value) => onChange(field.key, value)}
        />
      ))}
    </>
  );
}

/** The catalog's own view class for this action — the authority on which body
 *  renders the section. */
function useCapabilityClass(capabilityRef: string) {
  return useQuery({
    queryKey: ["capability-class", capabilityRef],
    queryFn: async () => {
      const detail = await getCapabilityDetail(capabilityRef);
      return detail.capability_class;
    },
    staleTime: 60 * 60_000,
    enabled: capabilityRef !== "",
  });
}

// ── One section card ─────────────────────────────────────────────────────────

function SectionCard({
  section,
  values,
  disabled,
  onChange,
  onConnect,
  onRemove,
  stepNames,
}: {
  section: SectionView;
  values: Record<string, string>;
  disabled: boolean;
  onChange: (key: string, value: string) => void;
  onConnect: (ref: string) => void;
  /** Absent when this part cannot be dropped — a trigger, or the last step. */
  onRemove?: () => void;
  /** step id → its name, so a reference reads as words on this card too. */
  stepNames: Map<string, string>;
}) {
  const connection = useProviderConnection(section.provider);
  const needsConnect = connection.data?.status === "not_connected";
  const capabilityClass = useCapabilityClass(section.capabilityRef).data ?? null;
  const Body = sectionBodyFor(capabilityClass, section.provider);

  return (
    <div className="border-t border-surface-container-high/70">
      <div className="flex flex-row items-center gap-2.5 px-4 pt-3 pb-1.5">
        <ConnectorIcon connector={section.provider} size={18} />
        <span className="text-[13.5px] font-semibold">{section.title}</span>
        <span className="ml-auto flex items-center gap-2 text-right text-[10px] font-bold uppercase tracking-wider text-outline">
          {/* What this part IS, in the words the picker uses — "step · jsonata"
              told the reader nothing about whether it was an app, a judgement
              or a reshaping. Same vocabulary as Add a step. */}
          {partKindLabel(section)}
          {connection.data && connection.data.status !== "not_required" ? (
            <span
              className={cn(
                "rounded-full px-2 py-px text-[9.5px] font-semibold normal-case tracking-normal",
                needsConnect
                  ? "border border-amber-300 text-amber-700"
                  : "bg-sidebar-accent text-sidebar-accent-foreground",
              )}
            >
              {needsConnect ? "○ not connected" : "● connected"}
            </span>
          ) : null}
        </span>
        {onRemove && !disabled ? (
          <button
            type="button"
            onClick={onRemove}
            title={`Remove ${section.title}`}
            className="text-outline transition-colors hover:text-destructive"
          >
            <Trash2 className="size-3.5" />
          </button>
        ) : null}
      </div>
      <div className="flex flex-col gap-2.5 px-4 pb-3.5 pt-1">
        {needsConnect && connection.data ? (
          <div className="flex items-center justify-between gap-3 rounded-lg bg-surface-container-low px-3 py-2 text-xs text-on-surface-variant">
            <span>
              {labelOf(section.provider)} isn&apos;t connected yet — the plan still
              builds; this step stays paused until it is.
            </span>
            <Button size="sm" onClick={() => onConnect(connection.data.ref)}>
              Connect
            </Button>
          </div>
        ) : null}
        <Body
          section={section}
          values={values}
          disabled={disabled}
          onChange={onChange}
          stepNames={stepNames}
        />
        {section.fields.length === 0 && !needsConnect ? (
          <div className="text-xs text-on-surface-variant">Ready — nothing to fill in.</div>
        ) : null}
      </div>
    </div>
  );
}

function FieldWithOptions(props: {
  section: SectionView;
  field: FieldView;
  value: string;
  disabled: boolean;
  onChange: (value: string) => void;
  stepNames: Map<string, string>;
}) {
  const options = useFieldOptions(props.section, props.field);
  return <Field {...props} options={options} />;
}

// ── The wizard ───────────────────────────────────────────────────────────────

export interface PlanCardStackProps {
  interaction: PlanApprovalInteraction;
  /** Only "pending" is interactive; everything else renders inert. */
  status: InteractionStatus;
  /** Sends the CardResponse (approve with folded operations, or decline). */
  onRespond: (response: CardResponse, summary: string) => void;
  /** Override the primary button. The default assumes chat, where approving
   *  builds immediately; inside the create wizard nothing is built yet, so
   *  "Approve & build" would be a lie. */
  approveLabel?: string;
  /** Hide Cancel where declining has no meaning — a wizard step you can simply
   *  walk back from. */
  showDecline?: boolean;
  /** One quiet line above the title naming what this plan sets up ("Setting
   *  up: Candidate intake"). Passed only by surfaces holding several artifacts
   *  (an app conversation); the everyday bound-workflow card says nothing new. */
  targetLabel?: string | null;
  /** An app plan's closing step — connect what it needs and switch it on. */
  onOpenConnectors?: () => void;
  /** The part card pending under this app plan, drawn inside its row. */
  nested?: NestedPart;
  /** A skipped part's second chance. */
  onRetryPart?: (name: string) => void;
  /** Runs a built part once before the app is switched on. */
  onTryPart?: (name: string) => Promise<PartTrial>;
  /** Picks a cut-short build up again with the parts still to do. */
  onContinueBuild?: (parts: PlanChange[]) => void;
  /** The app is switched on — the checklist's last step is done. */
  appLive?: boolean;
}

type NestedPart = {
  interaction: PlanApprovalInteraction;
  status: InteractionStatus;
  onRespond: (response: CardResponse, summary: string) => void;
};

const STATUS_LABEL: Record<Exclude<InteractionStatus, "pending">, string> = {
  answered: "Approved & built",
  declined: "Declined",
  superseded: "Replaced by a newer plan",
};

function planTitle(interaction: PlanApprovalInteraction): string {
  for (const op of interaction.operations) {
    if (op.op === "rename_workflow") return op.name;
  }
  return "Review plan";
}

export function PlanCardStack({
  interaction,
  status,
  onRespond,
  approveLabel = "Approve & build",
  showDecline = true,
  targetLabel = null,
  onOpenConnectors,
  nested,
  onRetryPart,
  onTryPart,
  onContinueBuild,
  appLive,
}: PlanCardStackProps) {
  const router = useRouter();
  const proposed = useMemo(() => buildSections(interaction), [interaction]);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(
      proposed.flatMap((section) =>
        section.fields.map((field) => [field.key, field.initial]),
      ),
    ),
  );
  // Dropped by the user before approving. Kept as ids rather than filtered out
  // of `proposed`, so Undo costs nothing and the plan itself is never mutated.
  const [removed, setRemoved] = useState<string[]>([]);
  const [sent, setSent] = useState(false);
  const [expanded, setExpanded] = useState(false);
  // One part at a time while the plan is still being answered: each
  // connector gets its own card, walked with Back / Next, Approve on the
  // last. The rail above keeps the whole plan in view so the peephole
  // problem the old wizard had (judging a 5-step plan through step 2) does
  // not return. A resolved card shows every part at once, read-only.
  const [active, setActive] = useState(0);

  const sections = useMemo(
    () => proposed.filter((section) => !removed.includes(section.id)),
    [proposed, removed],
  );
  const dropped = proposed.filter((section) => removed.includes(section.id));

  const disabled = status !== "pending" || sent;
  const requiredFields = sections.flatMap((section) =>
    section.fields.filter((field) => field.state === "required_empty"),
  );
  const unanswered = requiredFields.filter((field) => !(values[field.key] ?? "").trim());
  const triggers = sections.filter((section) => section.role === "trigger").length;
  // The rail and one-part-at-a-time stay AFTER approval too: collapsing an
  // eight-part plan into one long card the moment it is approved is exactly
  // when it becomes unreadable, and it is still the record of what was built.
  // Every part's id → the name shown on it. A reference to another part then
  // renders as that part's name on this card, exactly as on the canvas.
  const stepNames = useMemo(
    () => new Map(proposed.map((section) => [section.id, section.title])),
    [proposed],
  );
  const stepwise = sections.length > 1;
  const answering = status === "pending" && !sent;
  const current = Math.min(active, Math.max(sections.length - 1, 0));
  const currentUnanswered = stepwise
    ? sections[current].fields.filter(
        (field) => field.state === "required_empty" && !(values[field.key] ?? "").trim(),
      ).length
    : 0;
  const onLast = current >= sections.length - 1;
  /** A plan with no steps in it counts changes instead — there is nothing to
   *  call a step, and saying "0 steps" about a helper is just wrong. */
  const agentPlan = sections.some((section) => section.role === "agent");

  /** A step the user dropped. Triggers have no remove operation, and the last
   *  remaining step cannot go — the backend refuses that, so the button does
   *  too rather than promising something the save would undo. */
  const removable = (section: SectionView) =>
    section.role === "step" &&
    section.id !== "setup" &&
    sections.filter((row) => row.role === "step" && row.id !== "setup").length > 1;

  const drop = (sectionId: string) => setRemoved((rest) => [...rest, sectionId]);

  const approve = () => {
    setSent(true);
    // A step the plan was REPLACING already exists in the base document (a
    // template's own steps), so dropping its operation is not enough — it has
    // to be removed explicitly. A step the plan was ADDING simply never gets
    // added, and `remove_step` on it would fail as "step not found".
    const explicitRemovals = proposed
      .filter((section) => removed.includes(section.id))
      .filter((section) =>
        interaction.operations.some(
          (op) => op.op === "replace_step" && op.step_id === section.id,
        ),
      )
      .map((section) => ({ op: "remove_step" as const, step_id: section.id }));

    onRespond(
      {
        tool_call_id: interaction.tool_call_id,
        approved: true,
        operations: [
          ...foldAnswers(interaction.operations, sections, values, removed),
          ...explicitRemovals,
        ],
      },
      approveLabel,
    );
  };
  const decline = () => {
    setSent(true);
    onRespond(
      { tool_call_id: interaction.tool_call_id, approved: false, reason: "user declined" },
      "Cancel that plan",
    );
  };
  const connect = (ref: string) =>
    router.push(`/integrations?connect=${encodeURIComponent(ref)}`);

  // An APP plan lives HERE, in the chat: what it connects to, its working
  // parts, what the team will open — and the accept button. The pane beside
  // it shows only the app itself. Once built, the same card is the build's
  // checklist, ticking as parts attach.
  if (interaction.target?.kind === "part") {
    return <NextPartCard interaction={interaction} status={status} onRespond={onRespond} />;
  }

  if (interaction.target?.kind === "app") {
    return (
      <AppPlanCard
        interaction={interaction}
        status={status}
        sent={sent}
        onApprove={approve}
        onDecline={decline}
        onOpenConnectors={onOpenConnectors}
        nested={nested}
        onRetryPart={onRetryPart}
        onTryPart={onTryPart}
        onContinueBuild={onContinueBuild}
        appLive={appLive}
      />
    );
  }

  const inner = (
    <>
      {/* summary: sentence + counts, never op labels */}
      <div className="px-4 pb-2.5 pt-3.5">
        {targetLabel ? (
          <div className="mb-1 text-[11px] font-semibold uppercase tracking-wider text-primary">
            {targetLabel}
          </div>
        ) : null}
        <div className="flex items-center gap-2 text-[15px] font-bold">
          {planTitle(interaction)}
          {status === "pending" && !expanded ? (
            <button
              type="button"
              onClick={() => setExpanded(true)}
              title="Open larger view"
              className="ml-auto text-on-surface-variant hover:text-on-surface"
            >
              <Maximize2 className="size-3.5" />
            </button>
          ) : null}
          {status !== "pending" ? (
            <span className="ml-auto inline-flex items-center gap-1 text-[11px] font-medium text-on-surface-variant">
              {status === "answered" ? <Check className="size-3.5" /> : <X className="size-3.5" />}
              {STATUS_LABEL[status as Exclude<InteractionStatus, "pending">]}
            </span>
          ) : null}
        </div>
        <div className="mt-1 text-[11px] font-semibold uppercase tracking-wider text-on-surface-variant">
          {agentPlan || sections.length === 0 ? (
            // An edit-only batch (rename, set a value, remove a step) has no
            // add/replace section to count — live it read "0 triggers · 0
            // steps" over an enabled Approve, as if approving would empty the
            // workflow. Count the changes the card lists instead.
            <>
              {(sections.length || interaction.changes.length)} change
              {(sections.length || interaction.changes.length) === 1 ? "" : "s"}
            </>
          ) : (
            <>
              {triggers} trigger{triggers === 1 ? "" : "s"} · {sections.length - triggers} step
              {sections.length - triggers === 1 ? "" : "s"}
            </>
          )}
        </div>
      </div>

      {/* The stage: EVERY step is its own card, stacked and all visible.
          There was a one-at-a-time wizard here (rail + Back/Next). It hid the
          plan it was asking you to approve: you cannot judge "is this the right
          workflow?" through a peephole showing step 2 of 5. The plan is a list
          of steps, so it reads as a list of cards, and the chat pane scrolls. */}
      <div className="bg-surface-container-low/40">
        {stepwise ? (
          <ol className="flex flex-wrap items-center gap-1.5 border-b border-surface-container-high/70 px-4 py-2.5">
            {sections.map((section, index) => {
              const open = section.fields.some(
                (field) => field.state === "required_empty" && !(values[field.key] ?? "").trim(),
              );
              return (
                <li key={section.id}>
                  <button
                    type="button"
                    onClick={() => setActive(index)}
                    aria-current={index === current ? "step" : undefined}
                    className={cn(
                      "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11.5px]",
                      index === current
                        ? "border-primary bg-primary/10 font-semibold text-primary"
                        : "border-outline-variant text-on-surface-variant hover:text-on-surface",
                    )}
                  >
                    <span className="tabular-nums">{index + 1}</span>
                    <span className="max-w-[14ch] truncate">{section.title}</span>
                    {open ? <span className="size-1.5 rounded-full bg-destructive" /> : null}
                  </button>
                </li>
              );
            })}
          </ol>
        ) : null}
        {(stepwise ? [sections[current]] : sections).map((section) => (
          <SectionCard
            key={section.id}
            section={section}
            values={values}
            disabled={disabled}
            onChange={(key, value) => setValues((cur) => ({ ...cur, [key]: value }))}
            onConnect={connect}
            onRemove={removable(section) ? () => drop(section.id) : undefined}
            stepNames={stepNames}
          />
        ))}
        {dropped.length && !disabled ? (
          <div className="flex flex-wrap items-center gap-2 border-t border-surface-container-high/70 px-4 py-2.5 text-[12px] text-on-surface-variant">
            <span>Removed:</span>
            {dropped.map((section) => (
              <button
                key={section.id}
                type="button"
                onClick={() => setRemoved((rest) => rest.filter((id) => id !== section.id))}
                className="inline-flex items-center gap-1 rounded-full border border-outline-variant px-2 py-0.5 hover:text-primary"
              >
                <Undo2 className="size-3" />
                {section.title}
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <div className="flex items-center gap-2.5 border-t border-surface-container-high/70 bg-surface-container-lowest/60 px-4 py-3">
        {stepwise ? (
          <Button
            variant="outline"
            onClick={() => setActive(current - 1)}
            disabled={current === 0}
            className="gap-1"
          >
            <ChevronLeft className="size-4" />
            Back
          </Button>
        ) : null}
        {stepwise && !onLast ? (
          <Button
            variant={answering ? "default" : "outline"}
            onClick={() => setActive(current + 1)}
            // Only an unanswered question blocks the walk, and only while the
            // plan is still being answered — a built plan is browsable.
            disabled={answering && currentUnanswered > 0}
            className="gap-1"
          >
            Next
            <ChevronRight className="size-4" />
          </Button>
        ) : null}
        {/* ONE approve, one condition. These used to be two branches —
            `answering && onLast` and `!stepwise && answering` — which are not
            mutually exclusive: a single-section plan has `onLast` true (0 >= 0)
            AND `stepwise` false, so both fired and the card grew two identical
            Approve buttons. A multi-step plan only ever satisfied the first,
            which is why it survived review. */}
        {answering && (stepwise ? onLast : true) ? (
          <Button onClick={approve} disabled={disabled || unanswered.length > 0}>
            {approveLabel}
          </Button>
        ) : null}
        {status === "pending" && showDecline ? (
          <Button variant="ghost" onClick={decline} disabled={sent}>
            Cancel
          </Button>
        ) : null}
        {status === "pending" && unanswered.length > 0 ? (
          <span className="ml-auto text-xs font-semibold text-destructive">
            {stepwise && !onLast && currentUnanswered > 0
              ? `${currentUnanswered} value${currentUnanswered > 1 ? "s" : ""} needed on this step`
              : `${unanswered.length} value${unanswered.length > 1 ? "s" : ""} still needed`}
          </span>
        ) : null}
      </div>
    </>
  );

  return (
    <>
      <div className="w-full max-w-[560px] overflow-hidden rounded-2xl border border-outline-variant/80 bg-card shadow-sm">
        {inner}
      </div>
      {/* Larger view: the SAME component instance, so every value typed in
          either surface is one shared state. Side-panel docking is the
          enhancement-list variant C. */}
      <Dialog open={expanded} onOpenChange={setExpanded}>
        <DialogContent className="max-h-[85vh] w-full max-w-3xl overflow-y-auto p-0">
          <DialogTitle className="sr-only">{planTitle(interaction)}</DialogTitle>
          {inner}
        </DialogContent>
      </Dialog>
    </>
  );
}

// ── The app plan card ────────────────────────────────────────────────────────

type PartState = "planned" | "building" | "built" | "skipped";

function partState(change: PlanChange): PartState {
  return change.status ?? "planned";
}

/**
 * The plan as the system it will be: sources → working parts → what the team
 * opens. Pending: read it and press Build. Answered: the same rows become a
 * checklist that ticks as the parts are built, ending on the one honest next
 * step — connect what it needs and switch it on.
 */
/** An app plan's next part, offered before it is built: what it will do and
 *  what it uses. Yes builds it; Skip moves on to the part after it. */
function NextPartCard({
  interaction,
  status,
  onRespond,
}: {
  interaction: PlanApprovalInteraction;
  status: InteractionStatus;
  onRespond: (response: CardResponse, summary: string) => void;
}) {
  const [sent, setSent] = useState(false);
  const part = interaction.changes.find((change) => change.kind === "part");
  const name = part?.name ?? "the next part";
  const answer = (approved: boolean) => {
    setSent(true);
    onRespond(
      approved
        ? { tool_call_id: interaction.tool_call_id, approved: true, operations: [] }
        : { tool_call_id: interaction.tool_call_id, approved: false, reason: "skipped" },
      approved ? `Build ${name}` : `Skip ${name}`,
    );
  };
  const outcome =
    status === "declined" ? "Skipped" : status === "superseded" ? "Replaced" : "Going ahead";
  return (
    <div className="rounded-2xl border border-outline-variant bg-surface px-4 py-3.5 text-sm">
      <p className="ui-label text-on-surface-variant">Next part</p>
      <p className="mt-1 font-medium text-on-surface">{name}</p>
      {part?.does ? <p className="mt-0.5 text-on-surface-variant">{part.does}</p> : null}
      {part?.uses?.length ? (
        <div className="mt-2 flex flex-wrap gap-1.5">
          {part.uses.map((use) => (
            <span
              key={use}
              className="rounded-full bg-surface-container px-2 py-0.5 text-xs text-on-surface-variant"
            >
              {use}
            </span>
          ))}
        </div>
      ) : null}
      {status === "pending" && !sent ? (
        <div className="mt-3 flex gap-2">
          <Button size="sm" onClick={() => answer(true)}>
            Build it
          </Button>
          <Button size="sm" variant="ghost" onClick={() => answer(false)}>
            Skip
          </Button>
        </div>
      ) : (
        <p className="mt-2 text-xs text-on-surface-variant">{outcome}</p>
      )}
    </div>
  );
}

function AppPlanCard({
  interaction,
  status,
  sent,
  onApprove,
  onDecline,
  onOpenConnectors,
  nested,
  onRetryPart,
  onTryPart,
  onContinueBuild,
  appLive = false,
}: {
  interaction: PlanApprovalInteraction;
  status: InteractionStatus;
  sent: boolean;
  onApprove: () => void;
  onDecline: () => void;
  onOpenConnectors?: () => void;
  nested?: NestedPart;
  onRetryPart?: (name: string) => void;
  onTryPart?: (name: string) => Promise<PartTrial>;
  onContinueBuild?: (parts: PlanChange[]) => void;
  appLive?: boolean;
}) {
  const parts = interaction.changes.filter((change) => change.kind === "part");
  // Each built row's one trial, by part name; ticks once a second while one runs.
  const [trials, setTrials] = useState<Record<string, TrialRow>>({});
  const [now, setNow] = useState(() => Date.now());
  const trying = Object.values(trials).some((row) => row.phase === "running");
  useEffect(() => {
    if (!trying) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [trying]);
  const tryOnce = async (name: string) => {
    if (!onTryPart) return;
    setTrials((rows) => ({ ...rows, [name]: { phase: "running", since: Date.now() } }));
    try {
      const result = await onTryPart(name);
      setTrials((rows) => ({ ...rows, [name]: { phase: "done", result } }));
    } catch (error) {
      const message = error instanceof Error ? error.message : "Something went wrong. Try again.";
      setTrials((rows) => ({ ...rows, [name]: { phase: "error", message } }));
    }
  };
  const sources = uniqueNames([
    ...parts.flatMap((part) => part.uses ?? []),
    ...parts.map((part) => part.keeps ?? ""),
  ]);
  const opens = parts.filter((part) => part.section);
  const building = status === "answered";
  const states = parts.map((part) => partState(part));
  const allDone = building && states.every((state) => state === "built" || state === "skipped");
  // Nothing pending and parts still unbuilt: the build stopped short of the plan.
  const stalled = building && !allDone && !nested && !states.includes("building");
  const remaining = parts.filter((_, index) => states[index] === "planned");
  const builtCount = states.filter((state) => state === "built").length;
  const nestAt = nested
    ? (() => {
        const at = states.indexOf("building");
        return at >= 0 ? at : states.findIndex((state) => state === "planned");
      })()
    : -1;

  return (
    <div className="rounded-2xl border border-outline-variant bg-card px-4 py-3.5">
      <div className="flex items-baseline justify-between gap-3">
        <div className="text-sm font-semibold text-on-surface">{planTitle(interaction)}</div>
        {building ? (
          <span className="shrink-0 text-xs tabular-nums text-on-surface-variant">
            {builtCount} of {parts.length} built
          </span>
        ) : null}
      </div>

      {status === "pending" && sources.length > 0 ? (
        <div className="mt-3">
          <Lane label="Connects to" />
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {sources.map((source) => (
              <span
                key={source}
                className="inline-flex items-center gap-1.5 rounded-md border border-outline-variant/70 bg-surface-container-lowest px-2 py-0.5 text-xs text-on-surface"
              >
                <Database className="size-3 text-primary" aria-hidden />
                {source}
              </span>
            ))}
          </div>
        </div>
      ) : null}

      <div className="mt-3">
        <Lane
          label={
            allDone ? "Built" : building ? "Building" : parts.length === 1 ? "Working part" : "Working parts"
          }
        />
        <ol className="mt-1.5 flex flex-col gap-1.5">
          {parts.map((part, index) => {
            const state = states[index];
            return (
              <li key={part.name} className="flex items-start gap-2.5 text-sm">
                <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center">
                  {state === "built" ? (
                    <span className="flex size-4 items-center justify-center rounded-full bg-emerald-500/15">
                      <Check className="size-2.5 text-emerald-600" strokeWidth={3} />
                    </span>
                  ) : state === "building" ? (
                    <Loader2 className="size-3.5 animate-spin text-primary" />
                  ) : state === "skipped" ? (
                    <Minus className="size-3.5 text-on-surface-variant/60" />
                  ) : part.part_kind === "agent" ? (
                    <Bot className="size-3.5 text-primary" />
                  ) : (
                    <Workflow className="size-3.5 text-primary" />
                  )}
                </span>
                <div className="min-w-0">
                  <div
                    className={
                      state === "skipped"
                        ? "text-on-surface-variant line-through"
                        : "font-medium text-on-surface"
                    }
                  >
                    {part.name}
                    {state === "built" && onTryPart ? (
                      <PartTrialLine
                        trial={trials[part.name ?? ""]}
                        now={now}
                        onTry={() => void tryOnce(part.name ?? "")}
                      />
                    ) : state === "building" ? (
                      <span className="ml-1.5 text-xs font-normal text-on-surface-variant">building…</span>
                    ) : state === "skipped" ? (
                      <span className="ml-1.5 inline-flex items-center gap-2 text-xs font-normal text-on-surface-variant">
                        <span className="no-underline">can&apos;t be set up yet</span>
                        {onRetryPart && !nested ? (
                          <button
                            type="button"
                            onClick={() => onRetryPart(part.name ?? "")}
                            className="font-medium text-primary underline-offset-2 hover:underline"
                          >
                            Try another way
                          </button>
                        ) : null}
                      </span>
                    ) : null}
                  </div>
                  {!building && part.does ? (
                    <div className="text-xs leading-snug text-on-surface-variant">{part.does}</div>
                  ) : null}
                  {nested && index === nestAt ? (
                    <div className="mt-2">
                      <CompactPartCard
                        interaction={nested.interaction}
                        onRespond={nested.onRespond}
                      />
                    </div>
                  ) : null}
                </div>
              </li>
            );
          })}
          {building ? (
            <li className="flex items-start gap-2.5 text-sm">
              <span className="mt-0.5 flex size-4 shrink-0 items-center justify-center">
                {appLive ? (
                  <Check className="size-3.5 text-primary" />
                ) : allDone ? (
                  <CircleDashed className="size-3.5 text-primary" />
                ) : (
                  <CircleDashed className="size-3.5 text-outline/50" />
                )}
              </span>
              <div className={allDone ? "font-medium text-on-surface" : "text-on-surface-variant/70"}>
                {appLive ? "Switched on" : "Switch it on"}
                {allDone && !appLive && sources.length > 0 ? (
                  <span className="ml-1.5 text-xs font-normal text-on-surface-variant">
                    connect {sources.join(", ")}
                  </span>
                ) : null}
              </div>
            </li>
          ) : null}
        </ol>
      </div>

      {status === "pending" && opens.length > 0 ? (
        <div className="mt-3">
          <Lane label="Your team opens" />
          <ul className="mt-1.5 flex flex-col gap-1">
            {opens.map((part) => (
              <li key={part.name} className="flex items-start gap-2.5 text-sm">
                <Table2 className="mt-0.5 size-3.5 shrink-0 text-primary" aria-hidden />
                <div className="min-w-0">
                  <span className="font-medium text-on-surface">{part.name}</span>
                  <span className="text-xs text-on-surface-variant">
                    {" "}
                    {[
                      part.entity ? `each row is one ${part.entity.toLowerCase()}` : null,
                      part.arrives ? `arrives from ${part.arrives}` : null,
                      part.keeps ? `kept in ${part.keeps}` : null,
                    ]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </div>
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {status === "pending" ? (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button onClick={onApprove} disabled={sent}>
            Build it
          </Button>
          <span className="text-xs text-on-surface-variant">or tell me what to change</span>
          <Button variant="ghost" size="sm" className="ml-auto" onClick={onDecline} disabled={sent}>
            Cancel
          </Button>
        </div>
      ) : allDone && !appLive && onOpenConnectors ? (
        <div className="mt-4">
          <Button size="sm" onClick={onOpenConnectors}>
            Connect &amp; switch on
          </Button>
        </div>
      ) : stalled && onContinueBuild && remaining.length > 0 ? (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <Button size="sm" onClick={() => onContinueBuild(remaining)}>
            Continue building
          </Button>
          <span className="text-xs text-on-surface-variant">
            {remaining.length} part{remaining.length === 1 ? "" : "s"} still to do
          </span>
        </div>
      ) : status !== "answered" ? (
        <p className="mt-2 text-sm text-on-surface-variant">{STATUS_LABEL[status]}</p>
      ) : null}
    </div>
  );
}

function Lane({ label }: { label: string }) {
  return (
    <div className="text-[11px] font-semibold uppercase tracking-wider text-on-surface-variant">
      {label}
    </div>
  );
}

type TrialRow =
  | { phase: "running"; since: number }
  | { phase: "done"; result: PartTrial }
  | { phase: "error"; message: string };

/** A built row's trial: the button, then how the one run went. */
function PartTrialLine({
  trial,
  now,
  onTry,
}: {
  trial: TrialRow | undefined;
  now: number;
  onTry: () => void;
}) {
  return (
    <span className="ml-1.5 inline-flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs font-normal text-on-surface-variant">
      {trial?.phase === "running" ? (
        <span className="inline-flex items-center gap-1.5">
          <Loader2 className="size-3 animate-spin text-primary" aria-hidden />
          Trying it… {formatDurationSeconds(Math.max(0, Math.round((now - trial.since) / 1000)))}
        </span>
      ) : null}
      {trial?.phase === "done" ? (
        <>
          <span>{describeTrial(trial.result)}</span>
          <Link
            href={`/runs/${trial.result.runId}`}
            className="font-medium text-primary underline-offset-2 hover:underline"
          >
            See the run
          </Link>
        </>
      ) : null}
      {trial?.phase === "error" ? <span>{trial.message}</span> : null}
      {trial?.phase !== "running" ? (
        <Button
          type="button"
          variant="ghost"
          size="sm"
          className="h-6 px-2 text-xs font-medium text-primary"
          onClick={onTry}
        >
          {trial ? "Try again" : "Try it once"}
        </Button>
      ) : null}
    </span>
  );
}

function uniqueNames(items: string[]): string[] {
  const seen = new Set<string>();
  return items.filter((item) => {
    const key = item.trim().toLowerCase();
    if (!key || seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}

/**
 * A part's approval, as a colleague would ask it: one line saying what the
 * part does, then only the blanks that still need a value — in the words of
 * the question, never the field name — and Approve / Skip. The steps live in
 * the pane beside the chat, not here.
 */
export function CompactPartCard({
  interaction,
  onRespond,
}: {
  interaction: PlanApprovalInteraction;
  onRespond: (response: CardResponse, summary: string) => void;
}) {
  const sections = useMemo(() => buildSections(interaction), [interaction]);
  const asked = useMemo(() => new Set(interaction.missing.map((item) => item.key)), [interaction]);
  // Two steps asking the same thing ("The ID of the spreadsheet") are told
  // apart by the step's name; a question asked once needs no prefix.
  const blanks = useMemo(() => {
    const rows = sections.flatMap((section) =>
      section.fields.filter((field) => asked.has(field.key)).map((field) => ({ field, section })),
    );
    const seen = new Map<string, number>();
    for (const { field } of rows) {
      const q = field.question ?? field.label;
      seen.set(q, (seen.get(q) ?? 0) + 1);
    }
    return rows.map(({ field, section }) => {
      const q = field.question ?? field.label;
      return { ...field, prompt: (seen.get(q) ?? 0) > 1 ? `${section.title} — ${q}` : q };
    });
  }, [sections, asked]);
  const [values, setValues] = useState<Record<string, string>>(() =>
    Object.fromEntries(blanks.map((field) => [field.key, field.initial])),
  );
  const [sent, setSent] = useState(false);
  const missingAny = blanks.some((field) => !(values[field.key] ?? "").trim());
  const sentence = useMemo(() => {
    const triggers = interaction.operations
      .filter((op) => op.op === "add_trigger")
      .map((op) => (op as { name?: string }).name ?? "")
      .filter(Boolean);
    const steps = interaction.operations
      .filter((op) => op.op === "add_step")
      .map((op) => (op as { name?: string; step_id?: string }).name ?? (op as { step_id?: string }).step_id ?? "")
      .filter(Boolean);
    return [triggers.join(" / "), ...steps].filter(Boolean).join(" → ");
  }, [interaction]);

  const approve = () => {
    setSent(true);
    onRespond(
      {
        tool_call_id: interaction.tool_call_id,
        approved: true,
        operations: foldAnswers(interaction.operations, sections, values),
      },
      "Approve this part",
    );
  };
  const skip = () => {
    setSent(true);
    onRespond(
      { tool_call_id: interaction.tool_call_id, approved: false, reason: "Skip this part for now" },
      "Skip this part",
    );
  };

  return (
    <div className="rounded-lg border border-outline-variant bg-surface-container-low px-3 py-2.5">
      {sentence ? (
        <p className="text-xs leading-relaxed text-on-surface-variant">{sentence}</p>
      ) : null}
      {blanks.length > 0 ? (
        <div className="mt-2 flex flex-col gap-2">
          <div className="text-xs font-medium text-on-surface">
            {blanks.length === 1 ? "One thing I need:" : `${blanks.length} things I need:`}
          </div>
          {blanks.map((field) => (
            <label key={field.key} className="flex flex-col gap-1 text-xs">
              <span className="text-on-surface-variant">{field.prompt}</span>
              <input
                id={`part-${interaction.tool_call_id}-${field.key}`}
                value={values[field.key] ?? ""}
                onChange={(event) =>
                  setValues((current) => ({ ...current, [field.key]: event.target.value }))
                }
                placeholder={field.valueType === "array" ? "one, two, three" : ""}
                className="rounded-md border border-outline-variant bg-surface-container-lowest px-2 py-1.5 text-sm text-on-surface outline-none focus-visible:ring-2 focus-visible:ring-ring/50"
              />
            </label>
          ))}
        </div>
      ) : null}
      <div className="mt-3 flex items-center gap-2">
        <Button size="sm" onClick={approve} disabled={sent || missingAny}>
          Approve
        </Button>
        <Button size="sm" variant="ghost" onClick={skip} disabled={sent}>
          Skip this part
        </Button>
      </div>
    </div>
  );
}
