"use client"

import { useMemo, useState } from "react"
import { Loader2, RotateCcw, Save } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { useEditOpsTemplate } from "@/features/ops/use-ops-templates"
import type { TemplateEdit } from "@/lib/api/ops"
import type { TemplateDetailOut } from "@/lib/api/templates"
import type { WorkflowJson, WorkflowStep } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"

/**
 * Edit the words a customer reads on one template.
 *
 * Deliberately text only. `capabilityRef`, `input`, `when`, `next` and
 * `on_failure` are authored in `catalog/templates/` and proved by the mapping
 * validator before a template can ship — editing them through a form would route
 * around that proof, and the change would be overwritten the next time the
 * catalogue is seeded. Names, descriptions and message bodies have no such
 * validator, which is exactly why they are the part worth editing live.
 */
export function OpsTemplateEditor({ template }: { template: TemplateDetailOut }) {
  const document = template.workflow_json as WorkflowJson
  const steps = useMemo(() => document.steps ?? [], [document])
  const inputs = useMemo(() => document.inputs ?? [], [document])

  const [draft, setDraft] = useState<TemplateEdit>({})
  const save = useEditOpsTemplate(template.id)

  /** Current value: the edit if this field has been touched, else what is stored.
   *  Comparing against the stored value is what makes "unsaved" meaningful. */
  const dirtyCount = useMemo(() => {
    let count = 0
    if (draft.name !== undefined) count += 1
    if (draft.description !== undefined) count += 1
    if (draft.outcome !== undefined) count += 1
    count += (draft.steps ?? []).reduce(
      (total, step) => total + Object.keys(step).filter((key) => key !== "id").length,
      0,
    )
    count += (draft.inputs ?? []).reduce(
      (total, spec) => total + Object.keys(spec).filter((key) => key !== "name").length,
      0,
    )
    return count
  }, [draft])

  const editStep = (id: string, patch: Partial<{ name: string; purpose: string; subject: string; body: string }>) =>
    setDraft((previous) => {
      const others = (previous.steps ?? []).filter((step) => step.id !== id)
      const mine = (previous.steps ?? []).find((step) => step.id === id) ?? { id }
      return { ...previous, steps: [...others, { ...mine, ...patch }] }
    })

  const editInput = (name: string, patch: Partial<{ label: string; description: string }>) =>
    setDraft((previous) => {
      const others = (previous.inputs ?? []).filter((spec) => spec.name !== name)
      const mine = (previous.inputs ?? []).find((spec) => spec.name === name) ?? { name }
      return { ...previous, inputs: [...others, { ...mine, ...patch }] }
    })

  const stepEdit = (id: string) => (draft.steps ?? []).find((step) => step.id === id)
  const inputEdit = (name: string) => (draft.inputs ?? []).find((spec) => spec.name === name)

  const submit = () => {
    if (!dirtyCount) return
    save.mutate(draft, {
      onSuccess: () => {
        setDraft({})
        toast.success("Saved. Customers see this now.")
      },
      onError: () =>
        toast.error("Not saved — editing templates needs an ops admin role."),
    })
  }

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-6 py-8">
      <section className="flex flex-col gap-4">
        <SectionTitle>How it is described</SectionTitle>
        <Field label="Template name" hint="Short, and the words the person already says out loud.">
          <Input
            value={draft.name ?? template.name}
            onChange={(event) => setDraft((p) => ({ ...p, name: event.target.value }))}
          />
        </Field>
        <Field
          label="Description"
          hint="Say when it runs and which systems it touches. This is the line on the card."
        >
          <Textarea
            rows={3}
            value={draft.description ?? template.description ?? ""}
            onChange={(event) => setDraft((p) => ({ ...p, description: event.target.value }))}
          />
        </Field>
        <Field label="Outcome" hint="What the owner gets. One sentence.">
          <Textarea
            rows={2}
            value={draft.outcome ?? ""}
            placeholder="Left blank keeps what is stored"
            onChange={(event) => setDraft((p) => ({ ...p, outcome: event.target.value }))}
          />
        </Field>
      </section>

      {inputs.length ? (
        <section className="flex flex-col gap-4">
          <SectionTitle>
            What the person sets up
            <span className="ml-2 font-normal text-muted-foreground">
              {inputs.length} question{inputs.length === 1 ? "" : "s"}
            </span>
          </SectionTitle>
          {inputs.map((spec) => (
            <div key={spec.name} className="flex flex-col gap-2 rounded-lg border border-outline-variant p-4">
              <span className="font-mono text-xs text-muted-foreground">{spec.name}</span>
              <Input
                value={inputEdit(spec.name)?.label ?? spec.label ?? ""}
                placeholder="Label"
                onChange={(event) => editInput(spec.name, { label: event.target.value })}
              />
              <Textarea
                rows={2}
                value={inputEdit(spec.name)?.description ?? spec.description ?? ""}
                placeholder="Help text — say where to find the value"
                onChange={(event) => editInput(spec.name, { description: event.target.value })}
              />
            </div>
          ))}
        </section>
      ) : null}

      <section className="flex flex-col gap-4">
        <SectionTitle>
          What happens
          <span className="ml-2 font-normal text-muted-foreground">
            {steps.length} step{steps.length === 1 ? "" : "s"}
          </span>
        </SectionTitle>
        {steps.map((step, index) => (
          <StepCard
            key={step.id}
            step={step}
            index={index + 1}
            edit={stepEdit(step.id)}
            onEdit={(patch) => editStep(step.id, patch)}
          />
        ))}
      </section>

      {/* Sticky, because the fields worth editing are spread over more than one
          screen and a save button at the bottom is one you scroll past. */}
      <div className="sticky bottom-0 -mx-6 flex items-center gap-3 border-t border-outline-variant bg-background/95 px-6 py-3 backdrop-blur">
        <span className="text-sm text-muted-foreground">
          {dirtyCount ? `${dirtyCount} unsaved change${dirtyCount === 1 ? "" : "s"}` : "No changes"}
        </span>
        <div className="ml-auto flex items-center gap-2">
          <Button
            type="button"
            size="sm"
            variant="ghost"
            disabled={!dirtyCount || save.isPending}
            onClick={() => setDraft({})}
          >
            <RotateCcw />
            Discard
          </Button>
          <Button type="button" size="sm" disabled={!dirtyCount || save.isPending} onClick={submit}>
            {save.isPending ? <Loader2 className="animate-spin" /> : <Save />}
            Save
          </Button>
        </div>
      </div>
    </div>
  )
}

/** The kind of step, in the words a non-technical reader uses. */
const KIND_LABEL: Record<string, string> = {
  connector: "App",
  transform: "Calculate",
  agent: "AI",
  human: "You decide",
  logic: "Decision",
  browser: "Portal",
}

function StepCard({
  step,
  index,
  edit,
  onEdit,
}: {
  step: WorkflowStep
  index: number
  edit?: { name?: string; purpose?: string; subject?: string; body?: string }
  onEdit: (patch: Partial<{ name: string; purpose: string; subject: string; body: string }>) => void
}) {
  const ref = step.capabilityRef ?? ""
  const [category, provider] = ref.split(".")
  const stored = (step.input ?? {}) as Record<string, unknown>
  // Only offer the message fields a send step actually carries: a step that never
  // had a body must not gain one from an editor.
  const subject = typeof stored.subject === "string" ? stored.subject : null
  const body = typeof stored.body === "string" ? stored.body : null

  return (
    <div className="flex flex-col gap-3 rounded-lg border border-outline-variant p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex size-6 shrink-0 items-center justify-center rounded-full bg-surface-container text-xs font-medium tabular-nums">
          {index}
        </span>
        <span
          className={cn(
            "rounded-full px-2 py-0.5 text-[11px] font-medium",
            category === "human"
              ? "bg-amber-500/15 text-amber-700 dark:text-amber-400"
              : "bg-surface-container text-on-surface-variant",
          )}
        >
          {KIND_LABEL[category] ?? category}
        </span>
        {provider ? (
          <span className="text-xs text-muted-foreground">{provider.replace(/_/g, " ")}</span>
        ) : null}
        {step.when ? (
          <span className="rounded-full bg-surface-container px-2 py-0.5 text-[11px] text-on-surface-variant">
            only sometimes
          </span>
        ) : null}
        <span className="ml-auto font-mono text-[11px] text-muted-foreground">{step.id}</span>
      </div>

      <Input
        value={edit?.name ?? step.name ?? ""}
        placeholder="What happens at this step"
        onChange={(event) => onEdit({ name: event.target.value })}
      />
      <Textarea
        rows={2}
        value={edit?.purpose ?? step.purpose ?? ""}
        placeholder="Why this step exists — shown when the step is opened"
        onChange={(event) => onEdit({ purpose: event.target.value })}
      />

      {subject !== null ? (
        <Field label="Subject line">
          <Input value={edit?.subject ?? subject} onChange={(e) => onEdit({ subject: e.target.value })} />
        </Field>
      ) : null}
      {body !== null ? (
        <Field
          label="Message the customer receives"
          hint="Anything in double braces is filled in from an earlier step. Leave those as they are."
        >
          <Textarea
            rows={7}
            className="font-mono text-xs"
            value={edit?.body ?? body}
            onChange={(event) => onEdit({ body: event.target.value })}
          />
        </Field>
      ) : null}
    </div>
  )
}

function SectionTitle({ children }: { children: React.ReactNode }) {
  return <h2 className="text-sm font-semibold text-on-surface">{children}</h2>
}

function Field({
  label,
  hint,
  children,
}: {
  label: string
  hint?: string
  children: React.ReactNode
}) {
  return (
    <label className="flex flex-col gap-1.5">
      <Label className="text-xs">{label}</Label>
      {children}
      {hint ? <span className="text-[11px] text-muted-foreground">{hint}</span> : null}
    </label>
  )
}
