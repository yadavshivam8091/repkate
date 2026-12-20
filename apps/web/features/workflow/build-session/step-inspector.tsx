"use client"

import { useMemo, useState } from "react"
import { useQueries, useQuery } from "@tanstack/react-query"
import { ChevronDown, Plus, Replace, Trash2, X } from "lucide-react"

import { ConnectorIcon } from "@/components/ui/connector-icon"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { getCapability, type CapabilityField } from "@/lib/api/integrations"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import type { WorkflowStep } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"

import { usePendingEditsCtx } from "./use-pending-edits"
import { Hint } from "@/components/ui/hint"
import { StepCardHeader } from "./graph/step-card-header"
import { VariableInput, type Variable } from "./variable-input"
import type { StepVisualStatus } from "./graph/step-status"
import { asText, coerce } from "./field-values"

export type InspectableStep = {
  id: string
  name?: string
  capabilityRef?: string
  capability_ref?: string
  input?: Record<string, unknown>
}

/**
 * One step, in sections: what it connects to, what it needs, what it can read,
 * and what comes after it.
 *
 * The shape every comparable product settled on — Zapier's stepped panel,
 * ActivePieces' Connection/Action/Props, n8n's node view — because the questions
 * are always those, in that order. What none of them do is make you leave the
 * panel to add the NEXT step, which is why the add strip is pinned to the bottom
 * here rather than living only on the canvas.
 *
 * Fields come from the capability's own input schema, plus any key the document
 * carries that the schema does not mention. Rendering only the document's keys —
 * which is what this did — meant a step just added showed "Nothing to fill in",
 * because a new step's `input` is empty by definition. That is the exact moment
 * the form matters.
 */
export function StepInspector({
  step,
  earlier,
  outstanding,
  missing,
  dependents,
  onBack,
  onAddAfter,
  onReplace,
}: {
  step: InspectableStep
  /** Steps before this one, with their stamped output shapes — the data this
   *  step is allowed to read. Referencing a LATER step is the dangling-reference
   *  error the validator rejects, so it is never offered. */
  earlier: Array<{ id: string; name: string; ref: string; outputs: string[] }>
  /** What readiness says is still missing for this step. */
  outstanding: string[]
  /** Unmet requirements incl. connections — used to show connection status. */
  missing: Array<{ provider_ref: string | null; connector: string | null }>
  /** Steps that read this one's output. Removing it without them is rejected by
   *  the validator, so the button has to say so. */
  dependents: Array<{ id: string; name: string }>
  onBack: () => void
  /** Open the connector→action panel, placed after this step. */
  onAddAfter?: () => void
  /** Swap what this step DOES, keeping its place in the flow. */
  onReplace?: () => void
}) {
  const ref = step.capabilityRef ?? step.capability_ref ?? ""
  const provider = refProvider(ref)
  const isHuman = ref.startsWith("human.")

  // The output FIELDS each earlier step actually produces come from the CATALOG
  // (the document stamps none), so we fetch each earlier step's capability. This
  // is what makes the offered references REAL — building them from the empty
  // document output produced `…output.output`, which the validator rejects as a
  // dangling reference (the error popups). A step whose schema declares nothing
  // still produces `result` (the connector maps `result: "$"`), so that is the
  // fallback — the same reference the templates use and the validator accepts.
  const earlierCaps = useQueries({
    queries: earlier.map((step) => ({
      queryKey: ["capability", step.ref],
      queryFn: () => getCapability(step.ref),
      enabled: Boolean(step.ref),
      staleTime: 5 * 60_000,
    })),
  })
  const variables: Variable[] = useMemo(
    () =>
      earlier.flatMap((step, i) => {
        const declared = earlierCaps[i]?.data?.outputs?.map((o) => o.name) ?? []
        const fields = declared.length > 0 ? declared : ["result"]
        return fields.map((field) => ({
          ref: `{{$.steps.${step.id}.output.${field}}}`,
          label: variableLabel({ name: step.name, outputs: fields }, field),
          step: step.name,
        }))
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [earlier, earlierCaps.map((q) => q.data).join("|")],
  )
  const stepNames = useMemo(
    () => new Map(earlier.map((step) => [step.id, step.name])),
    [earlier],
  )

  /** The form's shape. One cached request per capability — the same one the
   *  canvas uses for the card's description and its status. */
  const capability = useQuery({
    queryKey: ["capability", ref],
    queryFn: () => getCapability(ref),
    enabled: Boolean(ref),
    staleTime: 10 * 60_000,
    retry: false,
  })

  // Memoised: `?? {}` makes a new object each render, which would re-derive the
  // field list (and re-render the form) on every keystroke.
  const input = useMemo(() => (step.input ?? {}) as Record<string, unknown>, [step.input])
  /** Schema fields, then anything the document holds that the schema never
   *  declared — a step authored by chat can carry a key the catalogue dropped,
   *  and hiding it would make it uneditable. */
  const fields: CapabilityField[] = useMemo(() => {
    const declared = capability.data?.fields ?? []
    const known = new Set(declared.map((field) => field.name))
    const extra: CapabilityField[] = Object.keys(input)
      .filter((key) => !known.has(key))
      .map((key) => ({
        name: key,
        label: key.replace(/[_.]/g, " ").replace(/^\w/, (c) => c.toUpperCase()),
        type: "string",
        // The schema never mentioned this key — the document carries it, so we
        // render a text box and claim nothing about its type.
        declared: false,
        required: false,
        description: null,
        options: [],
      }))
    return [...declared, ...extra]
  }, [capability.data, input])

  /** Only what has been TYPED. The document is the value of record, so a field
   *  the user has not touched needs no state and cannot go stale. */
  const [edits, setEdits] = useState<Record<string, string>>({})
  const shown = (field: CapabilityField) => edits[field.name] ?? asText(input[field.name])

  const pending = usePendingEditsCtx()
  // Edits are buffered and applied to the local doc instantly, so there is no
  // in-flight state to disable on — the field is written the moment you commit.
  const busy = false

  const [showOptional, setShowOptional] = useState(false)

  const commit = (field: CapabilityField, override?: string) => {
    const raw = override ?? shown(field)
    const value = coerce(raw, field.type)
    const original = input[field.name]
    if (JSON.stringify(original ?? null) === JSON.stringify(value ?? null)) return
    // Buffered — the field updates on the canvas at once; Save persists it.
    pending.push({
      op: "update_step_input",
      step_id: step.id,
      // An emptied field is REMOVED, not set to "": a required field holding an
      // empty string reads as answered to anything that only checks for the key,
      // and that is how a step with nothing in it looked ready.
      ...(value === undefined
        ? { remove: [field.name] }
        : { set: { [field.name]: value } }),
    } as WorkflowOperation)
    setEdits((current) => {
      const next = { ...current }
      delete next[field.name]
      return next
    })
  }

  const remove = () => {
    // The validator rejects a removal that leaves a dangling reference, so the
    // only way to remove a depended-on step is to remove its dependents in the
    // SAME batch. Asked, never assumed — and buffered like every other edit, so
    // the whole removal persists together on Save.
    if (dependents.length > 0) {
      const names = dependents.map((entry) => entry.name).join(", ")
      const alsoRemove = window.confirm(
        `${dependents.length} later ${dependents.length === 1 ? "step reads" : "steps read"} ` +
          `this one's output (${names}).\n\nRemove ${dependents.length === 1 ? "it" : "them"} too?`,
      )
      if (!alsoRemove) return
      // Dependents first, then this step — the order the validator accepts.
      for (const entry of dependents) {
        pending.push({ op: "remove_step", step_id: entry.id } as WorkflowOperation)
      }
    }
    pending.push({ op: "remove_step", step_id: step.id } as WorkflowOperation)
    onBack()
  }

  const headerStatus: StepVisualStatus = isHuman
    ? "gate"
    : outstanding.length > 0
      ? "input"
      : "ready"

  // A connection is unmet when readiness lists this step's provider as missing.
  // Connections still bind at PUBLISH, not now — so "connected" here means the
  // account already has it, and its absence is a heads-up, not a blocker.
  const connectionUnmet =
    provider != null &&
    missing.some(
      (m) =>
        m.connector === provider ||
        (m.provider_ref ?? "").split(":")[1] === provider ||
        (m.provider_ref ?? "").includes(provider),
    )

  return (
    <div className="flex h-full min-h-0 flex-col">
      <StepCardHeader
        step={step as unknown as WorkflowStep}
        status={headerStatus}
        size="lg"
        subtitle={capability.data?.description}
        detail={outstanding[0]}
        className="shrink-0 border-b border-outline-variant"
        trailing={
          <span className="flex shrink-0 items-center gap-0.5">
            {/* Replace, not delete-then-add: the step keeps its id and its
                position, so every reference pointing AT it survives and the
                flow does not have to be rewired around a gap. */}
            {onReplace ? (
              <Hint label="Use a different app or action here">
                <button
                  type="button"
                  onClick={onReplace}
                  className="grid size-7 place-items-center rounded-md text-on-surface-variant transition-colors hover:bg-surface-container hover:text-primary"
                >
                  <Replace className="size-3.5" />
                </button>
              </Hint>
            ) : null}
            <button
              type="button"
              onClick={() => void remove()}
              disabled={busy}
              title="Delete this node"
              className="grid size-7 place-items-center rounded-md text-on-surface-variant transition-colors hover:bg-surface-container hover:text-error disabled:opacity-50"
            >
              {busy ? <Spinner className="size-3.5" /> : <Trash2 className="size-3.5" />}
            </button>
            <button
              type="button"
              onClick={onBack}
              title="Close"
              className="grid size-7 place-items-center rounded-md text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface"
            >
              <X className="size-4" />
            </button>
          </span>
        }
      />

      <div className="min-h-0 flex-1 overflow-y-auto">
        {/* a · Connection status — connected, or a heads-up it is not yet. */}
        {provider ? (
          <div className="flex items-center gap-2 border-b border-outline-variant/70 px-4 py-2.5">
            <ConnectorIcon connector={provider} size={15} />
            <span className="text-xs font-medium text-on-surface capitalize">
              {provider.replace(/_/g, " ")}
            </span>
            {connectionUnmet ? (
              <span className="ml-auto inline-flex items-center gap-1 text-[11px] font-medium text-amber-600 dark:text-amber-400">
                <span className="size-1.5 rounded-full bg-amber-500" />
                Not connected yet
              </span>
            ) : (
              <span className="ml-auto inline-flex items-center gap-1 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
                <span className="size-1.5 rounded-full bg-emerald-500" />
                Connected
              </span>
            )}
          </div>
        ) : null}

        <div className="px-4 py-2.5">
          <span className="ui-label">Configure</span>
          {capability.isLoading ? (
            <p className="mt-1.5 flex items-center gap-2 text-xs text-on-surface-variant">
              <Spinner className="size-3.5" />
              Loading this step&apos;s fields…
            </p>
          ) : capability.isError ? (
            <p className="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-warning">
              Couldn&apos;t load this step&apos;s fields.
              <button
                type="button"
                onClick={() => void capability.refetch()}
                className="font-medium text-primary underline-offset-2 hover:underline"
              >
                Try again
              </button>
            </p>
          ) : fields.length === 0 ? (
            <p className="mt-1 text-xs text-on-surface-variant">
              Nothing to fill in. It runs when the step before it finishes.
            </p>
          ) : (
            <FieldList
              fields={fields}
              required
              busy={busy}
              variables={variables}
              stepNames={stepNames}
              value={shown}
              onEdit={(field, next) =>
                setEdits((current) => ({ ...current, [field.name]: next }))
              }
              onCommit={commit}
            />
          )}
        </div>

        {fields.some((field) => !field.required) ? (
          <div className="border-t border-outline-variant/70 px-4 py-2.5">
            <button
              type="button"
              onClick={() => setShowOptional((open) => !open)}
              className="flex w-full items-center justify-between gap-2 text-left"
            >
              <span className="ui-label">
                Optional · {fields.filter((field) => !field.required).length}
              </span>
              <ChevronDown
                className={cn(
                  "size-3.5 text-on-surface-variant transition-transform",
                  showOptional && "rotate-180",
                )}
              />
            </button>
            {showOptional ? (
              <FieldList
                fields={fields}
                required={false}
                busy={busy}
                variables={variables}
                stepNames={stepNames}
                value={shown}
                onEdit={(field, next) =>
                  setEdits((current) => ({ ...current, [field.name]: next }))
                }
                onCommit={commit}
              />
            ) : null}
          </div>
        ) : null}
      </div>

      {/* Add-after pinned; Remove now lives as the trash icon in the header.
          One button, not an embedded search: the pick happens in this same
          sheet's connector→action panel, like every other add. */}
      {onAddAfter ? (
        <div className="shrink-0 border-t border-outline-variant">
          <button
            type="button"
            onClick={onAddAfter}
            className="flex w-full items-center gap-2 px-3 py-2.5 text-left text-xs text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface"
          >
            <span className="flex size-5 items-center justify-center rounded-md border border-outline-variant">
              <Plus className="size-3" />
            </span>
            Add a step after this one
          </button>
        </div>
      ) : null}
    </div>
  )
}

/**
 * One group of fields — the required ones, or the optional ones.
 *
 * Widget per declared type, because the document stores the real JSON: a number
 * field that sends the string the user typed is rejected by the validator with a
 * type error, which is the whole reason the schema is worth fetching.
 */
function FieldList({
  fields,
  required,
  busy,
  variables,
  stepNames,
  value,
  onEdit,
  onCommit,
}: {
  fields: CapabilityField[]
  required: boolean
  busy: boolean
  variables: Variable[]
  stepNames: Map<string, string>
  value: (field: CapabilityField) => string
  onEdit: (field: CapabilityField, next: string) => void
  onCommit: (field: CapabilityField, override?: string) => void
}) {
  const shownFields = fields.filter((field) => field.required === required)
  if (shownFields.length === 0) return null
  return (
    <div className="mt-1.5 flex flex-col gap-2.5">
      {shownFields.map((field) => (
        <label key={field.name} className="flex flex-col gap-1">
          <span className="text-[11px] font-medium text-on-surface">
            {field.label}
            {field.required ? (
              <span className="ml-0.5 text-warning" title="Required">*</span>
            ) : null}
          </span>
          {field.description ? (
            <span className="text-[10px] leading-relaxed text-on-surface-variant">
              {field.description}
            </span>
          ) : null}

          {field.type === "boolean" ? (
            <span className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={value(field) === "true"}
                disabled={busy}
                onChange={(event) => onCommit(field, event.target.checked ? "true" : "false")}
                className="size-3.5 accent-[var(--color-primary)]"
              />
              <span className="text-[11px] text-on-surface-variant">
                {value(field) === "true" ? "Yes" : "No"}
              </span>
            </span>
          ) : field.options.length > 0 ? (
            <select
              value={value(field)}
              disabled={busy}
              onChange={(event) => onCommit(field, event.target.value)}
              className="h-8 rounded-lg border border-outline-variant bg-card px-2 text-[11px] text-on-surface"
            >
              <option value="">Not set</option>
              {field.options.map((option) => (
                <option key={option} value={option}>
                  {option}
                </option>
              ))}
            </select>
          ) : field.type === "number" || field.type === "integer" ? (
            <Input
              value={value(field)}
              disabled={busy}
              inputMode="decimal"
              onChange={(event) => onEdit(field, event.target.value)}
              onBlur={() => onCommit(field)}
              className="h-8 font-mono text-[11px]"
            />
          ) : (
            // Text, arrays and long copy: a token field. The user sees names and
            // types `@` (or clicks the ⧉) to insert a variable as a pill; the
            // stored value is the mixed text + {{…}} the document expects.
            <VariableInput
              value={value(field)}
              variables={variables}
              stepNames={stepNames}
              multiline={isLongText(field)}
              disabled={busy}
              placeholder={
                field.type === "array" ? "one, two, three" : "Type, or @ to insert data"
              }
              onCommit={(next) => onCommit(field, next)}
            />
          )}
        </label>
      ))}
    </div>
  )
}

/** Field/step keys a person actually reads. Acronyms stay upper; everything
 *  else is sentence case. Mirrors the backend `common.labels` list. */
const VAR_ACRONYMS: Record<string, string> = {
  gstin: "GSTIN", gst: "GST", pan: "PAN", tan: "TAN", hsn: "HSN", sac: "SAC",
  irn: "IRN", awb: "AWB", upi: "UPI", ifsc: "IFSC", msme: "MSME", tds: "TDS",
  id: "ID", otp: "OTP", url: "URL", cin: "CIN", trrn: "TRRN", esi: "ESI",
}

function humaniseVar(raw: string): string {
  const words = raw.replace(/[-_]+/g, " ").trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return ""
  const out = words.map((w) => VAR_ACRONYMS[w.toLowerCase()] ?? w.toLowerCase())
  const first = out[0]
  out[0] = first === first.toUpperCase() ? first : first[0].toUpperCase() + first.slice(1)
  return out.join(" ")
}

/** A readable name for one output. A generic field (`result`, `output`) carries
 *  no meaning of its own, so it is named by the STEP it came from — "Check
 *  payment status" reads better than "Result". A named field is humanised as-is
 *  ("legal_name" → "Legal name"). The connector is never shown. */
function isGenericOutput(field: string): boolean {
  return /^(result|output|data|response|value|body|payload)$/i.test(field)
}

function variableLabel(
  entry: { name: string; outputs: string[] },
  field: string,
): string {
  if (isGenericOutput(field)) return humaniseVar(entry.name)
  return humaniseVar(field)
}

/** Whether a field is long free text and deserves a textarea rather than a
 *  one-line input. The schema has no "multiline" flag, so this reads the field
 *  name — the connectors are consistent enough (`body`, `message`, `content`,
 *  `description`, `template`, `prompt`, `text`, `note`) that the name is a
 *  reliable signal, and a wrong guess only changes the input's height. */
function isLongText(field: CapabilityField): boolean {
  if (field.type !== "string" || field.options.length > 0) return false
  return /(^|_)(body|message|content|description|template|prompt|text|note|caption|comment)s?($|_)/i.test(
    field.name,
  )
}

/** `connector.tally.gst_summary` → `tally`; anything else has no logo. */
function refProvider(ref: string): string | null {
  const parts = ref.split(".")
  return parts.length >= 3 && parts[0] === "connector" ? parts[1] : null
}

