"use client"

import { useMemo } from "react"

import { describeSchedule } from "@/lib/schedule"
import type { TemplateDetailOut } from "@/lib/api/templates"
import type {
  WorkflowInputSpec,
  WorkflowJson,
  WorkflowStep,
  WorkflowTrigger,
} from "@/lib/sdk/contract/workflow-json"
import { asText, isEmpty } from "@/features/workflow/build-session/field-values"
import {
  conditionToWords,
  eventTriggerToWords,
  failureToWords,
  HIDDEN_FIELDS,
  humanise,
  isRefToken,
  refToWords,
  valueWord,
  type NameContext,
} from "@/features/ops/config-language"
import { cn } from "@/lib/utils"

/**
 * A template's configuration, read-only — the values every step is already
 * filled with, the way they read when a workflow is built from this template.
 *
 * The sibling "Edit wording" tab lets an admin change the words; this shows the
 * whole filled shape and changes nothing. It never prints the document's
 * shorthand: references become the name of the step they read from, a schedule
 * becomes a sentence, connector code and the raw cron are hidden. All of that
 * phrasing lives in config-language.ts.
 */
export function OpsTemplateConfigView({ template }: { template: TemplateDetailOut }) {
  const document = template.workflow_json as WorkflowJson
  const steps = useMemo(() => document.steps ?? [], [document])
  const triggers = useMemo(() => document.triggers ?? [], [document])
  const inputs = useMemo(() => document.inputs ?? [], [document])
  const output = document.output ?? {}

  const ctx = useMemo<NameContext>(() => {
    const names = new Map<string, string>()
    for (const trigger of triggers) names.set(trigger.id, triggerShortName(trigger))
    for (const step of steps) {
      names.set(step.id, step.name?.trim() || humanise(refOf(step).split(".").pop() ?? step.id))
    }
    const labels = new Map<string, string>()
    for (const spec of inputs) labels.set(spec.name, spec.label?.trim() || humanise(spec.name))
    return {
      stepName: (id) => names.get(id) ?? humanise(id),
      inputLabel: (name) => labels.get(name) ?? humanise(name),
    }
  }, [triggers, steps, inputs])

  return (
    <div className="mx-auto flex w-full max-w-3xl flex-col gap-8 px-6 py-8">
      {triggers.length > 0 ? (
        <Section title="How it starts">
          {triggers.map((trigger) => (
            <p key={trigger.id} className="text-sm text-on-surface">
              {triggerLine(trigger)}
            </p>
          ))}
        </Section>
      ) : null}

      {inputs.length > 0 ? (
        <Section title="What you set up first" count={`${inputs.length} question${inputs.length === 1 ? "" : "s"}`}>
          {inputs.map((spec) => (
            <InputCard key={spec.name} spec={spec} label={ctx.inputLabel(spec.name)} />
          ))}
        </Section>
      ) : null}

      <Section title="What happens" count={`${steps.length} step${steps.length === 1 ? "" : "s"}`}>
        {steps.length === 0 ? (
          <p className="text-sm text-muted-foreground">This template has no steps.</p>
        ) : (
          steps.map((step, index) => (
            <StepConfigCard key={step.id} step={step} index={index + 1} ctx={ctx} />
          ))
        )}
      </Section>

      {Object.keys(output).length > 0 ? (
        <Section title="What you get at the end">
          <dl className="flex flex-col gap-2.5">
            {Object.entries(output).map(([key, value]) => (
              <ConfigRow key={key} label={humanise(key)} value={value} ctx={ctx} />
            ))}
          </dl>
        </Section>
      ) : null}
    </div>
  )
}

/** The kind of step, in the words a non-technical reader uses. Mirrors the
 *  editor tab so the two views name a step the same way. */
const KIND_LABEL: Record<string, string> = {
  connector: "App",
  transform: "Calculate",
  agent: "AI",
  human: "You decide",
  logic: "Decision",
  browser: "Portal",
}

function StepConfigCard({
  step,
  index,
  ctx,
}: {
  step: WorkflowStep
  index: number
  ctx: NameContext
}) {
  const ref = refOf(step)
  const [category, provider] = ref.split(".")
  const condition = conditionToWords(step.when, ctx)
  const failure = failureToWords((step as { on_failure?: unknown }).on_failure)
  const fields = Object.entries(step.input ?? {}).filter(
    ([key, value]) => !HIDDEN_FIELDS.has(key) && !isEmpty(value),
  )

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
        <span className="ml-auto font-mono text-[11px] text-muted-foreground">{step.id}</span>
      </div>

      {step.name ? <p className="text-sm font-medium text-on-surface">{step.name}</p> : null}
      {step.purpose ? <p className="text-xs text-on-surface-variant">{step.purpose}</p> : null}

      {condition ? (
        <p className="rounded-md bg-surface-container-low px-2 py-1 text-xs text-on-surface-variant">
          {condition}
        </p>
      ) : null}

      {fields.length > 0 ? (
        <dl className="flex flex-col gap-2.5 border-t border-outline-variant pt-3">
          {fields.map(([key, value]) => (
            <ConfigRow key={key} label={humanise(key)} value={value} ctx={ctx} />
          ))}
        </dl>
      ) : null}

      {category === "transform" ? (
        <p className="text-xs text-muted-foreground">Works out values from the settings above.</p>
      ) : null}

      {failure ? <p className="text-xs text-muted-foreground">{failure}</p> : null}
    </div>
  )
}

function InputCard({ spec, label }: { spec: WorkflowInputSpec; label: string }) {
  const hasDefault = spec.default !== undefined && spec.default !== null && !isEmpty(spec.default)
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-outline-variant p-4">
      <div className="flex items-center gap-2">
        <span className="text-sm font-medium text-on-surface">{label}</span>
        {spec.required ? (
          <span className="rounded-full bg-surface-container px-1.5 py-0.5 text-[10px] font-medium text-on-surface-variant">
            required
          </span>
        ) : null}
      </div>
      {spec.description ? (
        <p className="text-xs text-on-surface-variant">{spec.description}</p>
      ) : null}
      {hasDefault ? (
        <p className="text-xs text-muted-foreground">Default: {asText(spec.default)}</p>
      ) : null}
    </div>
  )
}

function ConfigRow({ label, value, ctx }: { label: string; value: unknown; ctx: NameContext }) {
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-4">
      <dt className="w-44 shrink-0 text-xs font-medium tracking-wide text-muted-foreground uppercase">
        {label}
      </dt>
      <dd className="min-w-0 flex-1 text-sm break-words text-on-surface">
        <Value value={value} ctx={ctx} />
      </dd>
    </div>
  )
}

/** A single stored value, with every `{{$.path}}` turned into the name of what
 *  it reads from. One level of nesting (a human gate's context, a calculation's
 *  inputs) is rendered as its own rows; deeper than that falls back to text. */
function Value({ value, ctx, depth = 0 }: { value: unknown; ctx: NameContext; depth?: number }) {
  if (isRefToken(value)) return <RefChip>{refToWords(value, ctx)}</RefChip>
  if (typeof value === "string") return <RefText text={value} ctx={ctx} />
  if (typeof value === "boolean") return <>{valueWord(value)}</>
  if (typeof value === "number") return <>{String(value)}</>

  if (Array.isArray(value)) {
    if (!value.some(isRefToken)) return <>{value.map((entry) => asText(entry)).join(", ")}</>
    return (
      <span className="flex flex-wrap items-center gap-1">
        {value.map((entry, index) => (
          <Value key={index} value={entry} ctx={ctx} depth={depth + 1} />
        ))}
      </span>
    )
  }

  if (value && typeof value === "object") {
    if (depth >= 1) return <>{asText(value)}</>
    return (
      <dl className="flex flex-col gap-1 rounded-md bg-surface-container-low p-2">
        {Object.entries(value as Record<string, unknown>).map(([key, nested]) => (
          <div key={key} className="flex flex-col gap-0.5 text-xs sm:flex-row sm:gap-2">
            <span className="w-32 shrink-0 text-muted-foreground">{humanise(key)}</span>
            <span className="min-w-0 flex-1">
              <Value value={nested} ctx={ctx} depth={depth + 1} />
            </span>
          </div>
        ))}
      </dl>
    )
  }

  return <>{asText(value)}</>
}

/** A string that may carry reference tokens mixed with plain text — an email
 *  body, a subject line. Each token becomes a chip; the text keeps its layout. */
function RefText({ text, ctx }: { text: string; ctx: NameContext }) {
  const segments = text.split(/(\{\{\s*\$\.[^}]+\}\})/g)
  return (
    <span className="break-words whitespace-pre-wrap">
      {segments.map((segment, index) =>
        /^\{\{\s*\$\.[^}]+\}\}$/.test(segment) ? (
          <RefChip key={index}>{refToWords(segment, ctx)}</RefChip>
        ) : (
          <span key={index}>{segment}</span>
        ),
      )}
    </span>
  )
}

function RefChip({ children }: { children: React.ReactNode }) {
  return (
    <span className="mx-0.5 inline rounded bg-sidebar-accent px-1 py-0.5 text-[11.5px] font-semibold text-sidebar-accent-foreground">
      {children}
    </span>
  )
}

function Section({
  title,
  count,
  children,
}: {
  title: string
  count?: string
  children: React.ReactNode
}) {
  return (
    <section className="flex flex-col gap-4">
      <h2 className="text-sm font-semibold text-on-surface">
        {title}
        {count ? <span className="ml-2 font-normal text-muted-foreground">{count}</span> : null}
      </h2>
      {children}
    </section>
  )
}

/** `connector.tally.outstanding_by_party` → the ref, tolerating the snake-case
 *  spelling older documents were authored with. */
function refOf(step: WorkflowStep): string {
  return step.capabilityRef ?? (step as { capability_ref?: string }).capability_ref ?? ""
}

/** A trigger's short name, for a reference that reads from it. A schedule reads
 *  as "Schedule"; an event reads as its action ("New deal"). */
function triggerShortName(trigger: WorkflowTrigger): string {
  const ref = trigger.capabilityRef ?? ""
  if (ref.includes("schedule")) return "Schedule"
  return humanise(ref.split(".").pop() ?? trigger.id)
}

/** The one line describing how a trigger fires. A schedule goes through
 *  `describeSchedule` so the cron is never shown. */
function triggerLine(trigger: WorkflowTrigger): string {
  const ref = trigger.capabilityRef ?? ""
  if (ref.includes("schedule")) {
    return (
      describeSchedule((trigger.input ?? {}) as { cron_expression: string; timezone?: string | null }) ??
      "On a schedule."
    )
  }
  return eventTriggerToWords(ref)
}
