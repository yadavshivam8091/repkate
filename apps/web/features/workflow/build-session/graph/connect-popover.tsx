"use client"

import { useMemo, useState } from "react"
import { useQueries } from "@tanstack/react-query"
import { ArrowRight, Braces } from "lucide-react"
import { toast } from "sonner"

import { Spinner } from "@/components/ui/spinner"
import { getCapability, type CapabilityField } from "@/lib/api/integrations"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import type { WorkflowStep } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"

import { usePendingEditsCtx } from "../use-pending-edits"
import { stepRef } from "../field-values"

/**
 * What a dragged connection means.
 *
 * In n8n and the reference build, the line you draw IS the data flow. In our
 * engine it is not: order comes from the steps array, and data flow comes from a
 * reference inside a field — `{{$.steps.get_file.output.data}}`. So releasing a
 * drag on an input port cannot just draw a line; it has to ask the one question
 * the line leaves out, which is WHICH FIELD the data lands in, and then write it.
 *
 * That makes this one gesture replace five: select the step, find the field,
 * open the data picker, pick the source, pick the output.
 *
 * Only type-compatible fields are offered. The validator checks a reference
 * against the target field's full schema, so offering `created` (a number) for a
 * text field would author a step the server rejects — better to not offer it than
 * to explain the rejection afterwards.
 */
export function ConnectPopover({
  source,
  target,
  at,
  onDone,
  onCancel,
}: {
  source: WorkflowStep
  target: WorkflowStep
  /** Where to open, in pixels inside the canvas surface. */
  at: { x: number; y: number }
  onDone: () => void
  onCancel: () => void
}) {
  const [outputName, setOutputName] = useState<string | null>(null)
  const pending = usePendingEditsCtx()
  // Wiring is buffered and applied to the local doc at once — no in-flight state.
  const busy = false

  const [sourceCap, targetCap] = useQueries({
    queries: [stepRef(source), stepRef(target)].map((ref) => ({
      queryKey: ["capability", ref],
      queryFn: () => getCapability(ref),
      enabled: Boolean(ref),
      staleTime: 10 * 60_000,
      retry: false,
    })),
  })

  /** The outputs this step actually produces. The document's stamped `output` map
   *  is the truth for a saved step; the catalogue fills in the types. */
  const outputs = useMemo(() => {
    const stamped = Object.keys(
      (source as { output?: Record<string, unknown> }).output ?? {},
    )
    const declared = sourceCap.data?.outputs ?? []
    if (stamped.length === 0) return declared
    const byName = new Map(declared.map((field) => [field.name, field]))
    return stamped.map(
      (name) =>
        byName.get(name) ?? {
          name,
          label: name,
          type: "string" as const,
          // The document stamped this output but the catalogue does not describe
          // it, so its type is genuinely unknown — not "string".
          declared: false,
          required: false,
          description: null,
          options: [],
        },
    )
  }, [source, sourceCap.data])

  const chosen = outputs.find((entry) => entry.name === outputName) ?? outputs[0] ?? null

  /**
   * Fields on the target that can hold this output — the server's rule, verified
   * against it: the types must MATCH, and an output the schema never typed goes
   * anywhere because the validator cannot prove otherwise.
   *
   * The tempting rule — "a string field takes anything, references interpolate
   * into text" — is wrong: `created` (a number) into a text field comes back
   * `type_mismatch`. Offering it would author a step the save then refuses.
   */
  const accepts = useMemo(() => {
    const fields = targetCap.data?.fields ?? []
    if (!chosen) return fields
    if (!chosen.declared) return fields
    return fields.filter((field) => field.type === chosen.type)
  }, [targetCap.data, chosen])

  const connect = (field: CapabilityField) => {
    if (!chosen) return
    const expression = `{{$.steps.${source.id}.output.${chosen.name}}}`
    // Buffered — the reference lands in the field on the canvas at once; Save
    // persists it with the rest of the batch.
    pending.push({
      op: "update_step_input",
      step_id: target.id,
      // An array field takes a list of one: the reference is a single value,
      // not one item per comma.
      set: { [field.name]: field.type === "array" ? [expression] : expression },
    } as WorkflowOperation)
    toast.success(`${chosen.label} → ${field.label}`)
    onDone()
  }

  const loading = sourceCap.isLoading || targetCap.isLoading

  return (
    <>
      <button
        type="button"
        aria-label="Cancel"
        onClick={onCancel}
        className="absolute inset-0 z-10 cursor-default"
      />
      <div
        style={{ left: at.x, top: at.y }}
        className="absolute z-20 flex max-h-72 w-80 flex-col overflow-hidden rounded-xl border border-outline-variant bg-card shadow-lg"
      >
        {/* What is being connected, and from which output. One select rather than
            a second list: the question "which output" usually has one answer, and
            "which field" never does. */}
        <div className="flex shrink-0 items-center gap-1.5 border-b border-outline-variant px-3 py-2 text-xs">
          <span className="min-w-0 truncate font-medium text-on-surface">
            {source.name ?? source.id}
          </span>
          {outputs.length > 1 ? (
            <select
              value={chosen?.name ?? ""}
              onChange={(event) => setOutputName(event.target.value)}
              className="min-w-0 max-w-[7.5rem] shrink rounded-md border border-outline-variant bg-surface-container px-1.5 py-0.5 font-mono text-[11px] text-on-surface"
            >
              {outputs.map((entry) => (
                <option key={entry.name} value={entry.name}>
                  {entry.name}
                </option>
              ))}
            </select>
          ) : chosen ? (
            <span className="shrink-0 rounded-md bg-surface-container px-1.5 py-0.5 font-mono text-[11px] text-on-surface-variant">
              {chosen.name}
            </span>
          ) : null}
          <ArrowRight className="size-3 shrink-0 text-on-surface-variant" />
          <span className="min-w-0 truncate font-medium text-on-surface">
            {target.name ?? target.id}
          </span>
        </div>

        <div className="min-h-0 flex-1 overflow-y-auto p-1.5">
          {loading ? (
            <p className="flex items-center gap-2 p-2 text-xs text-on-surface-variant">
              <Spinner className="size-3.5" />
              Reading both steps…
            </p>
          ) : accepts.length === 0 ? (
            <p className="p-2 text-xs text-on-surface-variant">
              {chosen
                ? `Nothing on ${target.name ?? target.id} takes a ${chosen.type}. Pick another output, or set the field by hand.`
                : "This step produces nothing to pass on."}
            </p>
          ) : (
            <ul className="flex flex-col gap-0.5">
              {accepts.map((field) => (
                <li key={field.name}>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void connect(field)}
                    className={cn(
                      "flex w-full items-center gap-2 rounded-lg px-2 py-1.5 text-left transition-colors",
                      "hover:bg-surface-container",
                    )}
                  >
                    <Braces className="size-3.5 shrink-0 text-on-surface-variant" />
                    <span className="min-w-0 flex-1 truncate text-xs text-on-surface">
                      {field.label}
                    </span>
                    {field.required ? (
                      <span className="shrink-0 text-[10px] font-medium text-warning">required</span>
                    ) : null}
                    <span className="shrink-0 font-mono text-[10px] text-on-surface-variant">
                      {field.type}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </>
  )
}
