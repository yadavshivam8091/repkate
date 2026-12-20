"use client"

import { useMemo, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import {
  AlignLeft,
  GitBranch,
  ListChecks,
  Maximize2,
  Minimize2,
  UserRound,
  Workflow,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import { FlowCanvas } from "@/features/workflow/build-session/graph/FlowCanvas"
import { connectorUsage, type Step } from "@/features/apps/app-flow"
import { getTemplate, type TemplatePreviewOut } from "@/lib/api/templates"
import { APP_ACCENTS } from "@/lib/app-accent"
import { categoryMeta } from "@/lib/app-categories"
import { cn } from "@/lib/utils"
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"

/**
 * A workflow template's listing.
 *
 * Deliberately the app listing's twin: the questions before using a template are
 * the questions before installing an app — what will it do, what will it touch,
 * what happens after I press the button — so it is the same page with a
 * template's facts in it. The library's cards became one card for the same
 * reason.
 *
 * What it replaced: one 16:9 pastel illustration PER STEP, alternating sides,
 * each containing a rounded rectangle that repeated the step's own name and the
 * words "Included in this template". Twelve steps meant twelve of those, and
 * their backgrounds were inline hex, so they ignored the theme. Nothing on the
 * page showed the actual workflow, which the template carries in full.
 *
 * ONE commit button. "Preview steps" and "Learn more" both scrolled you down the
 * same page you were already on — two buttons that did not leave, beside the one
 * that mattered.
 */
export type TemplatePreviewPageProps = {
  preview: TemplatePreviewOut
  busy?: boolean
  onSetup: () => void
}

type View = "steps" | "canvas" | "descriptions"

export function TemplatePreviewPage({ preview, busy, onSetup }: TemplatePreviewPageProps) {
  // Details first and by default: it is the view that answers "what does this do"
  // in words, which is the question someone opening a template has. The cards are
  // for browsing it afterwards.
  const [view, setView] = useState<View>("descriptions")
  const [expanded, setExpanded] = useState(false)
  const meta = categoryMeta(preview.category)
  const Icon = meta.icon

  /** The document itself — the steps, their order and their capabilities. The
   *  preview payload carries labels only; this is what makes both views real. */
  const detail = useQuery({
    queryKey: ["templates", preview.id, "detail"],
    queryFn: () => getTemplate(preview.id),
    staleTime: 5 * 60_000,
  })
  const document = detail.data?.workflow_json as WorkflowJson | undefined

  const rows = useMemo(() => stepRows(document), [document])
  /** Step id → the number shown on its card. The trigger has no number, so the
   *  count starts at the first real step. */
  const numberOf = useMemo(() => {
    const numbers = new Map<string, number>()
    let n = 0
    for (const row of rows) {
      if (row.kind === "trigger") continue
      n += 1
      const id = (row as { id?: string }).id
      if (id) numbers.set(id, n)
    }
    return (id: string) => numbers.get(id) ?? null
  }, [rows])
  const accounts = useMemo(
    () => connectorUsage(rows.filter((row) => row.kind !== "trigger").map(toStep)),
    [rows],
  )

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 px-6 py-8 md:px-10">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3">
          {/* The category's own tone, the same tile the card you clicked had. */}
          <span
            className={cn(
              "flex size-12 shrink-0 items-center justify-center rounded-2xl",
              meta.solid,
            )}
          >
            <Icon className="size-5.5" />
          </span>
          <div className="min-w-0">
            <h1 className="text-headline-lg text-on-surface">{preview.name}</h1>
            <p className="text-body-base capitalize text-on-surface-variant">
              {[
                preview.category,
                `${preview.step_count} ${preview.step_count === 1 ? "step" : "steps"}`,
                preview.estimated_time ? `about ${preview.estimated_time}` : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          </div>
        </div>
        <div className="flex flex-col items-end gap-1">
          <Button disabled={busy} onClick={onSetup}>
            Use this template
          </Button>
          <span className="text-xs text-on-surface-variant">
            Your own copy. Nothing runs until you connect accounts.
          </span>
        </div>
      </div>

      <p className="max-w-3xl text-body-base leading-relaxed text-on-surface-variant">
        {preview.description ?? "Pre-configured automation, ready to set up."}
      </p>

      {/* The same rule the app listing draws under its header: top section above,
          the two sub-sections below. */}
      <div className="border-t border-outline-variant/70" />

      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_320px]">
        {/* SUB-SECTION ONE: the workflow itself. A panel with its switch on the
            top edge — the same shape the apps and workflows tables use, where the
            control that shapes the content sits inside the thing it shapes. */}
        <section className="card-raised flex min-w-0 flex-col overflow-hidden rounded-xl border border-outline-variant bg-card">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-outline-variant/70 px-4 py-3">
            <span className="ui-label">What it does</span>
            <div className="flex items-center gap-0.5 rounded-lg border border-outline-variant p-0.5">
              {(
                [
                  ["descriptions", "Details", AlignLeft],
                  ["canvas", "Canvas", GitBranch],
                  ["steps", "Steps", ListChecks],
                ] as Array<[View, string, typeof ListChecks]>
              ).map(([key, label, ViewIcon]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={view === key}
                  onClick={() => setView(key)}
                  className={cn(
                    "flex items-center gap-1.5 rounded-md px-2.5 py-1 text-xs transition-colors",
                    view === key
                      ? "bg-primary font-medium text-primary-foreground"
                      : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface",
                  )}
                >
                  <ViewIcon className="size-3.5" />
                  {label}
                </button>
              ))}
            </div>
          </div>

          {/* All three views share one height, and the two lists scroll inside it.
              A nineteen-step template drew a panel three screens tall, which
              pushed the rail's "how it works" off the page and made the switch
              itself scroll away. */}
          {view === "steps" ? (
            <div className="max-h-[60vh] overflow-y-auto p-4">
              <StepStory
                rows={rows}
                loading={detail.isLoading}
                labels={preview.step_labels}
                numberOf={numberOf}
              />
            </div>
          ) : view === "descriptions" ? (
            <div className="max-h-[60vh] overflow-y-auto p-4">
              <StepDetails
                rows={rows}
                loading={detail.isLoading}
                labels={preview.step_labels}
                numberOf={numberOf}
              />
            </div>
          ) : (
            <div className="relative h-[60vh] overflow-hidden">
              {document ? (
                <>
                  {/* Read-only: no connect handler and no requirements, because
                      this is "look at it", not "work on it". */}
                  <FlowCanvas
                    workflow={document}
                    setupRequirementRefs={new Set()}
                    missingRequirements={[]}
                  />
                  {/* 60vh inside a two-column page is not much room for a
                      nineteen-step graph. Maximise borrows the whole window and
                      hands it back. */}
                  <Button
 size="sm"
                    onClick={() => setExpanded(true)}
                    className="absolute right-3 top-3 z-10 border border-outline-variant bg-surface-container-high text-on-surface shadow-sm hover:bg-surface-container-highest"
                  >
                    <Maximize2 />
                    Maximise
                  </Button>
                </>
              ) : (
                <p className="p-6 text-sm text-on-surface-variant">Loading the flow…</p>
              )}
            </div>
          )}
        </section>

        {/* SUB-SECTION TWO: what it needs and what happens next. Its own panel
            beside the workflow, not a rail hanging off it — the two answer
            different questions and neither is a footnote to the other. */}
        <aside className="lg:sticky lg:top-20 lg:self-start">
          <div className="card-raised divide-y divide-outline-variant/70 overflow-hidden rounded-xl border border-outline-variant bg-card">
            {accounts.length > 0 ? (
              <div className="flex flex-col gap-2.5 p-4">
                <span className="ui-label">Accounts it uses</span>
                {/* The logo AND what it is for. A bare logo answers "does this
                    touch my accounting system" but not "to do what", which is the
                    question anyone handing over portal credentials has. */}
                <ul className="flex flex-col gap-2.5">
                  {accounts.map((entry) => (
                    <li key={entry.provider} className="flex items-start gap-2.5">
                      <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg border border-outline-variant bg-surface-container">
                        <ConnectorIcon connector={entry.provider} size={14} />
                      </span>
                      <span className="flex min-w-0 flex-col">
                        <span className="truncate text-xs font-medium capitalize text-on-surface">
                          {entry.provider}
                        </span>
                        <span className="line-clamp-2 text-xs leading-relaxed text-on-surface-variant">
                          {entry.uses.join(" · ")}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            <div className="flex flex-col gap-3 p-4">
              <span className="ui-label">How it works</span>
              <ol className="flex flex-col gap-3">
                {HOW_IT_WORKS.map((entry, index) => (
                  <li key={entry.title} className="flex items-start gap-2.5">
                    <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-surface-container text-[10px] font-semibold text-on-surface-variant">
                      {index + 1}
                    </span>
                    <span className="flex min-w-0 flex-col gap-0.5">
                      <span className="text-xs font-medium text-on-surface">{entry.title}</span>
                      <span className="text-xs leading-relaxed text-on-surface-variant">
                        {entry.body}
                      </span>
                    </span>
                  </li>
                ))}
              </ol>
            </div>

            {preview.tags.length > 0 ? (
              <div className="flex flex-col gap-2 p-4">
                <span className="ui-label">Tags</span>
                <div className="flex flex-wrap gap-1.5">
                  {preview.tags.map((tag) => (
                    <span
                      key={tag}
                      className="rounded-md border border-outline-variant px-2 py-0.5 text-xs text-on-surface-variant"
                    >
                      {tag}
                    </span>
                  ))}
                </div>
              </div>
            ) : null}
          </div>
        </aside>
      </div>

      {/* The same canvas, the same props, the whole window. Not blurred: the page
          behind is the thing you were reading. */}
      <Dialog open={expanded} onOpenChange={setExpanded}>
        <DialogContent
          // Inset rather than centred, and NOT the whole window: the sidebar stays
          // visible on the left so you never lose where you are, with a margin at
          // the top, right and bottom so it reads as a panel over the page rather
          // than a new screen. Full-bleed was worse in both directions — it hid
          // the nav and left nothing to click back to.
          //
          // `left-4` below `lg`, because the sidebar is off-canvas on a small
          // screen and reserving 17rem there would waste half the width.
          className="bottom-4 left-4 right-4 top-4 flex h-auto w-auto max-w-none translate-x-0 translate-y-0 flex-col gap-2 p-3 sm:max-w-none lg:bottom-6 lg:left-[17rem] lg:right-6 lg:top-6"
          overlayClassName="bg-black/25 supports-backdrop-filter:backdrop-blur-none"
        >
          <DialogTitle className="flex items-center gap-2 pr-8 text-sm font-medium text-on-surface">
            <GitBranch className="size-4 text-on-surface-variant" />
            {preview.name}
            <Button
 size="sm"
              onClick={() => setExpanded(false)}
              className="ml-auto border border-outline-variant bg-surface-container-high text-on-surface hover:bg-surface-container-highest"
            >
              <Minimize2 />
              Minimise
            </Button>
          </DialogTitle>
          <div className="min-h-0 flex-1 overflow-hidden rounded-lg border border-outline-variant">
            {document ? (
              <FlowCanvas
                workflow={document}
                setupRequirementRefs={new Set()}
                missingRequirements={[]}
              />
            ) : null}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  )
}

const HOW_IT_WORKS = [
  { title: "Use it", body: "You get your own copy as a draft. The template is untouched." },
  { title: "Connect your accounts", body: "Asked once, when you publish — not part-way through." },
  { title: "Publish to switch it on", body: "From then on it runs on its own schedule." },
  { title: "Approve when it asks", body: "Anything needing a person waits for you." },
]

type Row = {
  key: string
  label: string
  provider: string | null
  kind: "trigger" | "human" | "step"
  /** The capability itself — what the step DOES, before any prose. */
  ref: string
  /** A human gate's own question, verbatim from the document. The only prose a
   *  template actually ships per step. */
  prompt: string | null
  /** Ids of earlier steps this one reads, from `{{$.steps.<id>.output}}`. What
   *  turns a list into "…and then this uses that". */
  uses: string[]
}

const toStep = (row: Row): Step => ({ key: row.key, label: row.label, provider: row.provider })

/**
 * The document's trigger and steps, in order.
 *
 * Reads the stored document rather than the preview's `step_labels`, so a step
 * carries its capability — which is what gives it a logo, and what tells a human
 * gate apart from an automated step.
 */
function stepRows(document: WorkflowJson | undefined): Row[] {
  if (!document) return []
  const triggers = (document.triggers ?? []).map((trigger, index) => ({
    key: `trigger:${index}`,
    label: humanise(refOf(trigger)),
    provider: providerOf(refOf(trigger)),
    kind: "trigger" as const,
    ref: refOf(trigger),
    prompt: null,
    uses: [],
  }))
  const steps = (document.steps ?? []).map((step, index) => {
    const ref = refOf(step)
    const input = (step as { input?: Record<string, unknown> }).input ?? {}
    return {
      key: `step:${index}`,
      label: (step.name ?? "").trim() || humanise(ref),
      provider: providerOf(ref),
      kind: ref.startsWith("human.") ? ("human" as const) : ("step" as const),
      ref,
      prompt: promptOf(input),
      uses: referencedSteps(input),
      id: (step as { id?: string }).id ?? "",
    }
  })
  return [...triggers, ...steps]
}

/** A human gate's question, wherever the document keeps it. */
function promptOf(input: Record<string, unknown>): string | null {
  const context = input.context as { prompt?: unknown } | undefined
  const candidate = context?.prompt ?? input.prompt
  return typeof candidate === "string" && candidate.trim() ? candidate.trim() : null
}

/** Step ids this input reads from, in first-seen order. */
function referencedSteps(input: Record<string, unknown>): string[] {
  const seen: string[] = []
  for (const match of JSON.stringify(input).matchAll(/\{\{\$\.steps\.([A-Za-z0-9_]+)/g)) {
    if (!seen.includes(match[1])) seen.push(match[1])
  }
  return seen
}

function refOf(node: unknown): string {
  const record = node as { capabilityRef?: string; capability_ref?: string }
  return record?.capabilityRef ?? record?.capability_ref ?? ""
}

/** `connector.tally.gst_summary` → `tally`. Only a three-part `connector.*` ref
 *  names a provider; anything else has no logo to ask for. */
function providerOf(ref: string): string | null {
  const parts = ref.split(".")
  return parts.length >= 3 && parts[0] === "connector" ? parts[1] : null
}

function humanise(ref: string): string {
  const action = ref.split(".").pop() ?? ref
  const words = action.replace(/[-_]+/g, " ").trim()
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "Step"
}

/** Falls back to the preview's own labels while the document loads, so a view
 *  never starts empty. */
function rowsOrLabels(rows: Row[], labels: string[]): Row[] {
  if (rows.length > 0) return rows
  return labels.map((label, index) => ({
    key: `label:${index}`,
    label,
    provider: null,
    kind: "step" as const,
    ref: "",
    prompt: null,
    uses: [],
  }))
}

function EmptySteps({ loading }: { loading: boolean }) {
  return (
    <p className="rounded-xl border border-dashed border-outline-variant p-6 text-center text-sm text-on-surface-variant">
      {loading ? "Reading the template…" : "This template has no steps recorded."}
    </p>
  )
}

/** The icon a step earns: its connector's logo, a person for a human gate, or a
 *  generic mark. One place, so the three views cannot disagree. */
function StepMark({ row, size = 14 }: { row: Row; size?: number }) {
  if (row.provider) return <ConnectorIcon connector={row.provider} size={size} />
  if (row.kind === "human") return <UserRound className="size-3.5 text-warning" />
  return <Workflow className="size-3.5 text-on-surface-variant" />
}

/**
 * What a step does, in a sentence, from the document alone.
 *
 * Composed rather than stored, because a template ships prose for exactly one
 * kind of step — a human gate's own question — and nothing for the rest. So the
 * capability says what happens ("uses your Flipkart account to update listing"),
 * and the `{{$.steps.x}}` references say where its input came from ("using what
 * step 2 produced"), which is what turns a list of names into "this happens, then
 * this happens with that".
 *
 * Never invents: a step with nothing to say gets the short sentence and no
 * filler. This is what replaced "Included in this template" on every card.
 */
function describeStep(row: Row, numberOf: (id: string) => number | null): string {
  const parts = row.ref.split(".")
  const action = humanise(row.ref).toLowerCase()

  const uses = row.uses
    .map((id) => numberOf(id))
    .filter((n): n is number => n !== null)
    .map((n) => `step ${n}`)
  const tail = uses.length > 0 ? ` Uses what ${listOf(uses)} produced.` : ""

  if (row.kind === "trigger") {
    if (row.ref.includes("schedule")) return "Runs on a schedule, without anyone starting it."
    return `Starts this workflow when ${action}.`
  }
  if (row.kind === "human") {
    return row.prompt
      ? `Waits for a person: “${row.prompt}”${tail}`
      : `Pauses until someone approves.${tail}`
  }
  if (row.provider) {
    return `Uses your ${row.provider.replace(/_/g, " ")} account to ${action}.${tail}`
  }
  if (parts[0] === "agent") {
    return `Handled by the ${parts[1].replace(/_/g, " ")} agent.${tail}`
  }
  return `Runs automatically.${tail}`
}

function listOf(items: string[]): string {
  if (items.length === 1) return items[0]
  return `${items.slice(0, -1).join(", ")} and ${items[items.length - 1]}`
}

/**
 * STEPS — a coloured card on one side, what it does on the other.
 *
 * Decongested in three ways, because the first pass had too much in too little
 * space:
 *
 * 1. ONE box, not two. It was a bordered frame with a bordered card floating
 *    inside it, each with its own rounding and shadow — three edges deep before
 *    any content. The colour is the card now; no border at all.
 * 2. The name appears ONCE. It was in the card and again as the heading beside
 *    it, so half the words on the row were a repeat. The card carries the number
 *    and the mark; the prose carries the name and the sentence.
 * 3. Room to breathe — `gap-6` between rows and `p-4` inside, against `gap-4`
 *    and `p-3` before.
 */
function StepStory({
  rows,
  loading,
  labels,
  numberOf,
}: {
  rows: Row[]
  loading: boolean
  labels: string[]
  numberOf: (id: string) => number | null
}) {
  const shown = rowsOrLabels(rows, labels)
  if (shown.length === 0) return <EmptySteps loading={loading} />

  let index = 0
  return (
    <ol className="flex flex-col gap-6">
      {shown.map((row, position) => {
        const number = row.kind === "trigger" ? null : (index += 1)
        const accent = APP_ACCENTS[position % APP_ACCENTS.length].hero
        return (
          <li
            key={row.key}
            className={cn(
              "flex flex-col gap-4 sm:flex-row sm:items-center",
              position % 2 === 1 && "sm:flex-row-reverse",
            )}
          >
            {/* Colour only — no border, no nested card. */}
            <div
              className={cn(
                "flex w-full shrink-0 flex-col justify-between gap-3 rounded-2xl p-4 sm:max-w-[13rem]",
                accent,
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <span
                  className={cn(
                    "flex size-7 items-center justify-center rounded-full text-xs font-semibold tabular-nums",
                    row.kind === "trigger"
                      ? "bg-primary/15 text-primary"
                      : "bg-primary text-primary-foreground",
                  )}
                >
                  {number ?? "◇"}
                </span>
                <span className="flex size-7 items-center justify-center rounded-lg bg-surface-container-lowest">
                  <StepMark row={row} />
                </span>
              </div>
              <span className="text-[11px] font-medium uppercase tracking-wide text-on-surface-variant">
                {row.kind === "trigger"
                  ? "Trigger"
                  : row.kind === "human"
                    ? "Needs a person"
                    : (row.provider?.replace(/_/g, " ") ?? "Automatic")}
              </span>
            </div>

            <div className="min-w-0 flex-1">
              <h3 className="text-base font-semibold text-on-surface">{row.label}</h3>
              <p className="mt-1 max-w-prose text-body-sm leading-relaxed text-on-surface-variant">
                {describeStep(row, numberOf)}
              </p>
            </div>
          </li>
        )
      })}
    </ol>
  )
}

/**
 * DETAILS — the default view: what each step does, in order, in words.
 *
 * The spine and the small boxes stay, but each pointer now carries the SENTENCE
 * as well as the name — which is what makes this the description of the workflow
 * rather than an index of it. Reading it top to bottom tells you the whole story:
 * what starts it, what each step does, and which step's output the next one uses.
 *
 * Grouped by what a reader actually distinguishes — what starts it, what runs by
 * itself, and where it stops for a person — because "19 steps" is not a shape
 * anyone can hold, and "it pauses twice for approval" is.
 */
function StepDetails({
  rows,
  loading,
  labels,
  numberOf,
}: {
  rows: Row[]
  loading: boolean
  labels: string[]
  numberOf: (id: string) => number | null
}) {
  const shown = rowsOrLabels(rows, labels)
  if (shown.length === 0) return <EmptySteps loading={loading} />

  const waits = shown.filter((row) => row.kind === "human").length
  const automatic = shown.filter((row) => row.kind === "step").length

  let index = 0
  return (
    <div className="flex flex-col gap-4">
      {/* The shape of it, before the detail. */}
      <p className="text-body-sm text-on-surface-variant">
        {automatic} {automatic === 1 ? "step runs" : "steps run"} on their own
        {waits > 0
          ? `, and it stops ${waits === 1 ? "once" : `${waits} times`} for someone to act.`
          : ", start to finish, with nothing to approve."}
      </p>

      <ol className="relative flex flex-col gap-4 pl-7">
        <span aria-hidden className="absolute bottom-2 left-[9px] top-2 w-px bg-outline-variant" />
        {shown.map((row) => {
          const number = row.kind === "trigger" ? null : (index += 1)
          return (
            <li key={row.key} className="relative">
              <span className="absolute -left-7 top-1 flex size-[19px] items-center justify-center">
                <span
                  className={cn(
                    "rounded-full",
                    row.kind === "trigger"
                      ? "size-[9px] border-2 border-primary bg-background"
                      : row.kind === "human"
                        ? "size-2 bg-warning"
                        : "size-1.5 bg-outline",
                  )}
                />
              </span>
              <div className="flex items-center gap-2">
                <span className="flex size-5 shrink-0 items-center justify-center">
                  <StepMark row={row} />
                </span>
                <span className="text-sm font-medium text-on-surface">
                  {number ? `${number}. ` : ""}
                  {row.label}
                </span>
                {row.kind === "human" ? (
                  <span className="rounded-md bg-warning/12 px-1.5 py-0.5 text-[10px] font-medium text-warning">
                    Needs a person
                  </span>
                ) : null}
              </div>
              <p className="mt-1 max-w-prose pl-7 text-body-sm leading-relaxed text-on-surface-variant">
                {describeStep(row, numberOf)}
              </p>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
