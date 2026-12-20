"use client"

import { useState } from "react"
import Link from "next/link"
import { useQueries, useQuery } from "@tanstack/react-query"
import {
  AlertCircle,
  Check,
  CheckCircle2,
  ChevronRight,
  Circle,
  Pencil,
  Plus,
  Search,
  Trash2,
  GripVertical,
  Maximize2,
  TriangleAlert,
  Waypoints,
} from "lucide-react"

import { AppGlyph, AppGlyphPicker } from "@/components/ui/app-glyph"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import { FlowCanvas } from "@/features/workflow/build-session/graph/FlowCanvas"
import { PlanCardStack } from "@/features/plan-card"
import { AppOverviewHeader, AppOverviewParts } from "@/features/apps/app-overview"
import { stepsOf, type Step } from "@/features/apps/app-flow"
import { Button } from "@/components/ui/button"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "sonner"
import { useIntegrations } from "@/features/integrations/use-integrations"
import { useConfirm } from "@/lib/hooks/use-confirm"
import {
  partFromTemplate,
  partFromWorkflow,
  Providers,
  SourceRow,
  useSources,
  useTemplatePreviews,
} from "@/features/apps/create/sources"
import { rememberReturn, type AppDraft, type DraftPart } from "@/features/apps/create/draft"
import { getAppSetup, updateSection } from "@/lib/api/apps"
import { getReadiness, getVersionJson, getWorkflow } from "@/lib/api/workflows"
import {
  runWorkflowOperations,
  type WorkflowOperation,
} from "@/lib/api/workflow-operations"
import { APP_ACCENTS } from "@/lib/app-accent"
import { rowTone } from "@/lib/row-tone"
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"


/**
 * What the server accepts, mirrored here so the limit is enforced where it is
 * typed rather than discovered on submit.
 *
 * 200 is `AppCreate.name`'s own `max_length` — not a number invented for the
 * input, which would either reject names the API allows or let through ones it
 * refuses. A NAME_COMFORTABLE below it is where the table starts truncating, so
 * the field warns before it becomes a display problem.
 */
const NAME_MAX = 200
const NAME_COMFORTABLE = 48

type StepProps = {
  draft: AppDraft
  patch: (fields: Partial<AppDraft>) => void
}

// ── ① Name ──────────────────────────────────────────────────────────────────

export function StepName({ draft, patch }: StepProps) {
  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-col gap-2">
        <label htmlFor="app-name" className="text-sm font-medium text-on-surface">
          What should we call it?
        </label>
        <div className="flex items-center gap-3">
          <AppGlyph app={{ id: "draft", ...draft }} />
          <Input
            id="app-name"
            value={draft.name}
            onChange={(event) => patch({ name: event.target.value.slice(0, NAME_MAX) })}
            placeholder="Stock Desk"
            maxLength={NAME_MAX}
            aria-invalid={draft.name.length >= NAME_MAX}
            autoFocus
          />
        </div>
        <p
          className={cn(
            "text-xs",
            draft.name.length > NAME_COMFORTABLE
              ? "text-amber-600 dark:text-amber-400"
              : "text-on-surface-variant",
          )}
        >
          {draft.name.length >= NAME_MAX
            ? `That is the longest a name can be (${NAME_MAX} characters).`
            : draft.name.length > NAME_COMFORTABLE
              ? `Long names are shortened with “…” in lists — ${draft.name.length} characters so far.`
              : "What your team will call it — not what the workflows inside are called."}
        </p>
      </div>

      {/* All of it visible from the start. An earlier version revealed these
          once a name existed; it made the page feel like it was hiding things
          and left the card jumping as you typed. */}
      <div className="flex flex-col gap-6">
        <div className="flex flex-col gap-2">
          <span className="text-sm font-medium text-on-surface">Icon</span>
          <AppGlyphPicker value={draft.icon} onChange={(icon) => patch({ icon })} />
          <div className="flex items-center gap-2 pt-1">
            {APP_ACCENTS.map((option) => (
              <button
                key={option.value}
                type="button"
                aria-label={option.value}
                aria-pressed={draft.accent === option.value}
                onClick={() => patch({ accent: option.value })}
                className={cn(
                  "size-6 rounded-full transition-transform",
                  option.swatch,
                  draft.accent === option.value
                    ? "ring-2 ring-on-surface/40 ring-offset-2 ring-offset-card"
                    : "hover:scale-110",
                )}
              />
            ))}
          </div>
        </div>

        <div className="flex flex-col gap-2">
          <label htmlFor="app-description" className="text-sm font-medium text-on-surface">
            What is it for? <span className="font-normal text-on-surface-variant">(optional)</span>
          </label>
          <Textarea
            id="app-description"
            value={draft.description}
            onChange={(event) => patch({ description: event.target.value })}
            placeholder="Keeps marketplace stock in step with Tally."
            rows={2}
          />
          <p className="text-xs text-on-surface-variant">
            Shown under the name everywhere the app appears.
          </p>
        </div>
      </div>
    </div>
  )
}

// ── ② Parts ─────────────────────────────────────────────────────────────────

export function StepParts({
  draft,
  onAdd,
  onRemove,
}: Omit<StepProps, "patch"> & {
  /** Persists the part as a real section — the workflow copy happens there. */
  onAdd: (part: DraftPart) => void | Promise<void>
  onRemove: (key: string) => void | Promise<void>
}) {
  // One search per group: "gst" means different things to your own workflows
  // and to a catalog of 52 templates, and a shared box made the other list
  // empty out for no visible reason.
  const [workflowSearch, setWorkflowSearch] = useState("")
  const [templateSearch, setTemplateSearch] = useState("")
  const [category, setCategory] = useState("all")
  const [busy, setBusy] = useState<string | null>(null)
  const mine = useSources(workflowSearch)
  const sources = useSources(templateSearch)
  const templateRows =
    category === "all"
      ? sources.templateRows
      : sources.templateRows.filter((row) => row.category === category)
  const previews = useTemplatePreviews(templateRows)

  const countOf = (id: string) =>
    draft.parts.filter(
      (part) => part.source.kind !== "gallery" && part.source.id === id,
    ).length

  const addWorkflow = async (id: string) => {
    const row = mine.workflowRows.find((entry) => entry.id === id)
    if (row) await onAdd(partFromWorkflow(row))
  }

  const addTemplate = async (id: string) => {
    const row = templateRows.find((entry) => entry.id === id)
    if (!row) return
    setBusy(id)
    try {
      await onAdd(await partFromTemplate(row))
    } finally {
      setBusy(null)
    }
  }

  const removeAll = async (id: string) => {
    for (const part of draft.parts) {
      if (part.source.kind !== "gallery" && part.source.id === id) {
        await onRemove(part.key)
      }
    }
  }

  const toggle = (id: string, kind: "workflow" | "template") => {
    if (countOf(id) > 0) return void removeAll(id)
    return kind === "workflow" ? void addWorkflow(id) : void addTemplate(id)
  }



  return (
    <div className="flex flex-col gap-6">
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-sm text-on-surface">
          {draft.parts.length === 0
            ? "Choose what goes in it — as many as the job needs."
            : `${draft.parts.length} chosen`}
        </span>
      </div>

      {/* YOURS FIRST — an app is usually built out of what you already have,
          and a template is the fallback when you do not. */}
      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="ui-label">Your workflows · {mine.totals.workflows}</span>
          <div className="relative ml-auto min-w-40 sm:w-56">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-on-surface-variant" />
            <Input
              value={workflowSearch}
              onChange={(event) => setWorkflowSearch(event.target.value)}
              placeholder="Search your workflows"
              className="h-8 pl-8"
            />
          </div>
        </div>
        {mine.loading ? (
          <SkeletonGrid />
        ) : mine.workflowRows.length === 0 ? (
          <Empty text="You have no workflows yet — start from a template below." />
        ) : (
          <div className="grid gap-2 sm:grid-cols-2">
            {mine.workflowRows.slice(0, 8).map((row) => (
              <SourceRow
                key={row.id}
                title={row.name}
                meta={row.active_version_id ? "Live" : "Draft"}
                providers={row.providers}
                selected={countOf(row.id) > 0}
                count={countOf(row.id)}
                onToggle={() => toggle(row.id, "workflow")}
                onAddCopy={() => void addWorkflow(row.id)}
              />
            ))}
          </div>
        )}
        {mine.workflowRows.length > 8 ? (
          <p className="text-xs text-on-surface-variant">
            Showing 8 of {mine.workflowRows.length} — search to narrow it down.
          </p>
        ) : null}
      </section>

      <section className="flex flex-col gap-3 border-t border-outline-variant pt-5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="ui-label">Templates · {sources.totals.templates}</span>
          <div className="relative ml-auto min-w-40 sm:w-56">
            <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-on-surface-variant" />
            <Input
              value={templateSearch}
              onChange={(event) => setTemplateSearch(event.target.value)}
              placeholder="Search all templates"
              className="h-8 pl-8"
            />
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className="flex flex-wrap gap-1">
            {[["all", sources.totals.templates] as [string, number], ...sources.categories]
              .slice(0, 6)
              .map(([key, count]) => (
                <button
                  key={key}
                  type="button"
                  onClick={() => setCategory(key)}
                  className={cn(
                    // Square, like every other chip in the product.
                    "rounded-md border px-2 py-0.5 text-[11px] capitalize transition-colors",
                    category === key
                      ? "border-transparent bg-on-surface text-background"
                      : "border-outline-variant text-on-surface-variant hover:text-on-surface",
                  )}
                >
                  {key} {count}
                </button>
              ))}
          </div>
        </div>
        {sources.loading ? (
          <SkeletonGrid />
        ) : templateRows.length === 0 ? (
          <Empty text="No templates match that." />
        ) : (
          <div className="grid gap-2 sm:grid-cols-2">
            {templateRows.slice(0, 8).map((row) => {
              const preview = previews.get(row.id)
              const part = draft.parts.find(
                (entry) => entry.source.kind === "template" && entry.source.id === row.id,
              )
              return (
                <SourceRow
                  key={row.id}
                  title={row.name}
                  subtitle={row.description}
                  meta={
                    busy === row.id
                      ? "checking…"
                      : preview
                        ? `${preview.step_count} steps · ${row.category}`
                        : row.category
                  }
                  providers={preview?.required_connectors ?? []}
                  selected={Boolean(part)}
                  count={countOf(row.id)}
                  onToggle={() => toggle(row.id, "template")}
                  onAddCopy={() => void addTemplate(row.id)}
                />
              )
            })}
          </div>
        )}
      </section>

      <div className="flex items-start gap-2.5 rounded-xl border border-dashed border-outline-variant px-4 py-3">
        <Circle className="mt-0.5 size-3.5 shrink-0 text-on-surface-variant" />
        <p className="text-xs text-on-surface-variant">
          <span className="font-medium text-on-surface">Agents · none yet</span> — an agent
          answers and decides; a workflow runs steps. Agents and agent templates can&apos;t be
          added to an app yet.
        </p>
      </div>
    </div>
  )
}

// ── ③ Configure ─────────────────────────────────────────────────────────────

/**
 * What each chosen part is called, and what it still needs — one at a time.
 *
 * An accordion rather than a stack of open cards. Two templates side by side
 * meant two plan cards competing for the same attention, and the second one
 * silently won: people filled the last one they could see and thought they were
 * done. Open exactly one, finish it, and the next that needs work opens itself.
 *
 * Every part carries a state, and the same three states are used on the review
 * step and in the rail: ready · needs configuration · can't be set up. Nothing
 * downstream has to re-derive them.
 */
export function StepConfigure({
  draft,
  patch,
  appId,
  onChooseMore,
  onRemove,
}: StepProps & {
  /** The draft app these parts already belong to. Answers are applied to the
   *  COPY the section made, not carried to the end. */
  appId: string | null
  onChooseMore?: () => void
  onRemove: (key: string) => void | Promise<void>
}) {
  /**
   * Which cards are open — any number of them, including none.
   *
   * `null` means nobody has touched them yet, and the first unfinished one
   * opens itself as a starting point. Anything else is exactly what you chose,
   * so closing the last one leaves them all closed rather than springing one
   * back open.
   */
  const [open, setOpen] = useState<string[] | null>(null)
  // Which name is being edited. A row is READ-ONLY until you ask to change it:
  // an always-live input made every row look like a form to fill in, when the
  // name is usually already right.
  const [editing, setEditing] = useState<string | null>(null)
  // The row being dragged. Order here IS the order the app is created with —
  // the sections array is sent as-is — so this needs no endpoint.
  const [dragging, setDragging] = useState<string | null>(null)
  const { confirm, dialog } = useConfirm()

  const moveTo = (from: string, to: string) => {
    if (from === to) return
    const parts = [...draft.parts]
    const fromIndex = parts.findIndex((part) => part.key === from)
    const toIndex = parts.findIndex((part) => part.key === to)
    if (fromIndex < 0 || toIndex < 0) return
    const [moved] = parts.splice(fromIndex, 1)
    parts.splice(toIndex, 0, moved)
    patch({ parts })
    void commitOrder(parts)
  }

  /** Keyboard equivalent: a drag handle nobody can reach is not a control. */
  const nudge = (key: string, delta: number) => {
    const parts = [...draft.parts]
    const index = parts.findIndex((part) => part.key === key)
    const next = index + delta
    if (index < 0 || next < 0 || next >= parts.length) return
    const [moved] = parts.splice(index, 1)
    parts.splice(next, 0, moved)
    patch({ parts })
    void commitOrder(parts)
  }

  const rename = (key: string, name: string) =>
    patch({
      parts: draft.parts.map((part) => (part.key === key ? { ...part, name } : part)),
    })

  /**
   * The rename, written through when the part is real.
   *
   * Typing updated local state and nothing else, so renaming a part of an app
   * that already existed was silently discarded — there was no route to send it
   * to. On commit (blur, Enter, Escape) rather than per keystroke: one request
   * per rename instead of one per letter.
   */
  const commitName = async (key: string) => {
    setEditing(null)
    const part = draft.parts.find((entry) => entry.key === key)
    if (!appId || !part?.sectionId) return
    try {
      await updateSection(appId, part.sectionId, { name: part.name.trim() || "Section" })
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't rename that part")
    }
  }

  /** Order, written through for the same reason. Positions are sent for every
   *  real part rather than just the moved one: after a move every index below it
   *  has shifted, and the server stores an absolute position. */
  const commitOrder = async (parts: DraftPart[]) => {
    if (!appId) return
    try {
      await Promise.all(
        parts.map((part, index) =>
          part.sectionId ? updateSection(appId, part.sectionId, { position: index }) : null,
        ),
      )
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't save that order")
    }
  }

  /** The plan card hands back the SAME batch with answers folded in, so the
   *  part carries a plan that has already been validated — never a second one
   *  assembled here from loose values. */
  const applyPlan = async (key: string, operations: WorkflowOperation[]) => {
    const parts = draft.parts.map((part) =>
      part.key === key ? { ...part, operations, configured: true } : part,
    )
    patch({ parts })

    // The section already exists, so its answers are an EDIT to the copy this
    // app made — not something to carry to the end and send with creation.
    // Applied against the copy's current version, which is what makes a
    // second pass over the same card safe.
    const part = parts.find((entry) => entry.key === key)
    if (!appId || !part?.sectionId) return
    try {
      const workflowId =
        part.workflowId ?? (await sectionWorkflowId(appId, part.sectionId))
      if (!workflowId) return
      const workflow = await getWorkflow(workflowId)
      const base = workflow.draft_version_id ?? workflow.active_version_id
      if (!base) return
      const saved = await runWorkflowOperations({
        workflow_id: workflowId,
        base_version_id: base,
        client_request_id: crypto.randomUUID(),
        operations,
      })
      // A non-applied outcome comes back as HTTP 200 carrying its own status, so
      // nothing throws and this used to read as saved. `conflict` means someone
      // (or another tab) changed this workflow since the card was built, and
      // `rejected` means the answers did not validate — either way the part is
      // NOT configured, and saying so beats a silent no-op.
      if (saved.status !== "applied") {
        patch({
          parts: parts.map((entry) =>
            entry.key === key ? { ...entry, configured: false } : entry,
          ),
        })
        toast.error(
          saved.status === "conflict"
            ? "This part changed somewhere else — reopen it and answer again."
            : saved.problems?.[0]?.message ?? "Those answers weren't accepted.",
        )
        return
      }
      patch({
        parts: parts.map((entry) =>
          entry.key === key ? { ...entry, workflowId } : entry,
        ),
      })
    } catch (error) {
      toast.error(
        error instanceof Error ? error.message : "Couldn't save those answers",
      )
    }
    // Close what you just finished and open the next thing that wants
    // attention, leaving anything else you opened exactly as it was.
    const next = parts.find((part) => statusOf(part) === "needs" && part.key !== key)
    const rest = openKeys.filter((entry) => entry !== key)
    setOpen(next ? [...rest, next.key] : rest)
  }

  const remove = async (part: DraftPart) => {
    const ok = await confirm({
      title: `Remove ${part.name}?`,
      description: part.configured
        ? "The answers you filled in for it go too. Nothing that already exists is deleted — this only takes it out of the app you are building."
        : "Nothing that already exists is deleted — this only takes it out of the app you are building.",
      confirmLabel: "Remove",
      destructive: true,
    })
    if (!ok) return
    await onRemove(part.key)
    setOpen(openKeys.filter((entry) => entry !== part.key))
  }


  const outstanding = draft.parts.filter((part) => statusOf(part) === "needs")
  const openKeys = open ?? (outstanding[0] ? [outstanding[0].key] : [])
  const toggle = (key: string) =>
    setOpen(
      openKeys.includes(key) ? openKeys.filter((entry) => entry !== key) : [...openKeys, key],
    )

  return (
    <div className="flex flex-col gap-4">
      <p className="text-body-sm text-on-surface-variant">
        {draft.parts.length > 1 ? "Drag to reorder — this is the order your team sees. " : ""}
        {outstanding.length === 0
          ? "Everything is ready. Name them however your team talks about them."
          : `${outstanding.length} of ${draft.parts.length} still ${outstanding.length === 1 ? "needs" : "need"} setting up.`}
      </p>

      {draft.parts.map((part) => {
        const status = statusOf(part)
        const expanded = openKeys.includes(part.key)
        return (
          <section
            key={part.key}
            onDragOver={(event) => {
              if (!dragging || dragging === part.key) return
              event.preventDefault()
              moveTo(dragging, part.key)
            }}
            className={cn(
              "flex flex-col overflow-hidden rounded-xl border bg-card transition-colors",
              expanded ? "border-outline" : "border-outline-variant",
              dragging === part.key && "opacity-60 ring-2 ring-primary/40",
            )}
          >
            {/* The whole row is the target — hunting for a chevron is a
                needless act of aim. The name box and the delete button stop the
                click, since typing a name is not a request to collapse it. */}
            <div
              role="button"
              tabIndex={0}
              aria-expanded={expanded}
              onClick={() => toggle(part.key)}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") {
                  event.preventDefault()
                  toggle(part.key)
                }
              }}
              className={cn(
                "flex cursor-pointer flex-wrap items-center gap-2.5 rounded-t-xl bg-sidebar px-3 py-2.5 transition-colors",
                expanded ? "border-b border-outline-variant/60" : "rounded-b-xl",
              )}
            >
              {/* Grab handle. Native drag rather than a library: the list is
                  short, lives entirely in local state, and needs no sensors,
                  collision strategies or a 40kB dependency. */}
              <span
                draggable
                onDragStart={(event) => {
                  event.stopPropagation()
                  event.dataTransfer.effectAllowed = "move"
                  setDragging(part.key)
                }}
                onDragEnd={() => setDragging(null)}
                onClick={(event) => event.stopPropagation()}
                onKeyDown={(event) => {
                  if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return
                  event.preventDefault()
                  event.stopPropagation()
                  nudge(part.key, event.key === "ArrowUp" ? -1 : 1)
                }}
                tabIndex={0}
                role="button"
                aria-label={`Reorder ${part.name}. Use arrow up and down.`}
                title="Drag to reorder"
                className="shrink-0 cursor-grab text-on-surface-variant/60 transition-colors hover:text-on-surface active:cursor-grabbing"
              >
                <GripVertical className="size-4" />
              </span>

              <ChevronRight
                className={cn(
                  "size-4 shrink-0 text-on-surface-variant transition-transform duration-200",
                  expanded && "rotate-90",
                )}
              />
              {/* The kind, in colour: a workflow today, an agent when those
                  arrive. It reads as an icon rather than a word, which is what
                  lets the row stay one line. */}
              <span
                className={cn(
                  "flex size-7 shrink-0 items-center justify-center rounded-md",
                  // Same glyph and same hashed palette as the automations
                  // table, so a workflow looks like itself wherever it appears.
                  // An agent will get its own glyph on the same tones.
                  rowTone(part.key),
                )}
                title="Workflow"
              >
                <Waypoints className="size-3.5" />
              </span>

              {editing === part.key ? (
                <Input
                  value={part.name}
                  onChange={(event) => rename(part.key, event.target.value)}
                  onClick={(event) => event.stopPropagation()}
                  onKeyDown={(event) => {
                    event.stopPropagation()
                    if (event.key === "Enter" || event.key === "Escape") void commitName(part.key)
                  }}
                  onBlur={() => void commitName(part.key)}
                  className="h-8 max-w-56"
                  aria-label="Name this section"
                  autoFocus
                />
              ) : (
                <span className="group/name flex min-w-0 items-center gap-1.5">
                  <span className="truncate text-sm font-medium text-on-surface">
                    {part.name}
                  </span>
                  <button
                    type="button"
                    onClick={(event) => {
                      event.stopPropagation()
                      setEditing(part.key)
                    }}
                    title="Rename"
                    className="text-on-surface-variant opacity-0 transition-opacity group-hover/name:opacity-100 focus-visible:opacity-100"
                  >
                    <Pencil className="size-3.5" />
                    <span className="sr-only">Rename {part.name}</span>
                  </button>
                </span>
              )}

              <Providers providers={part.providers} />

              <PartStatus status={status} className="ml-auto" />

              <Button
 variant="ghost"
                size="icon"
                className="size-7 shrink-0"
                onClick={(event) => {
                  event.stopPropagation()
                  void remove(part)
                }}
                title={`Remove ${part.name}`}
              >
                <Trash2 />
                <span className="sr-only">Remove {part.name}</span>
              </Button>
            </div>

            {expanded ? (
              <div className="p-4 motion-safe:animate-in motion-safe:fade-in motion-safe:duration-200">
                {part.source.kind === "workflow" ? (
                  /* View mode: it already exists, with its steps and values
                     saved. Nothing to fill in — whatever it still needs is an
                     ACCOUNT, which is the next step's job. */
                  <WorkflowSteps
                    workflowId={(part.source as { id: string }).id}
                    providers={part.providers}
                  />
                ) : part.error ? (
                  <p className="flex items-start gap-2 text-sm text-amber-600 dark:text-amber-400">
                    <TriangleAlert className="mt-0.5 size-4 shrink-0" />
                    {part.error} Remove it, or leave it — it will be skipped.
                  </p>
                ) : part.operations.length > 0 ? (
                  <>
                    {/* The same card the template flow shows when a workflow is
                        built from a template — walk-through of the steps, then
                        its blanks. Reused rather than re-implemented so the two
                        cannot describe the same plan differently. */}
                    <PlanCardStack
                      interaction={{
                        kind: "plan_approval",
                        // Nothing is paused waiting on this: it is a wizard
                        // step, not a tool call.
                        tool_call_id: "",
                        operations: part.operations,
                        changes: [],
                        missing: part.asks,
                      }}
                      status={part.configured ? "answered" : "pending"}
                      approveLabel="Save these answers"
                      showDecline={false}
                      onRespond={(response) =>
                        response.approved && response.operations
                          ? void applyPlan(part.key, response.operations as WorkflowOperation[])
                          : undefined
                      }
                    />
                    {part.configured ? (
                      <p className="mt-2 text-xs text-on-surface-variant">
                        Saved — reopen this any time before creating.
                      </p>
                    ) : null}
                  </>
                ) : (
                  <p className="text-sm text-on-surface-variant">
                    Nothing to fill in for this one.
                  </p>
                )}
              </div>
            ) : null}
          </section>
        )
      })}

      {/* Back to the shelf with everything still selected — "add one more" is a
          normal thing to want, and starting over is not. */}
      {onChooseMore ? (
        <Button variant="outline" className="self-end" onClick={onChooseMore}>
          <Plus />
          Choose more
        </Button>
      ) : null}
      {dialog}
    </div>
  )
}

/**
 * A workflow you already own, read in place.
 *
 * The strip first — the same left-to-right pipeline the app listing uses for a
 * section, so one glance answers "what is this". Its steps are two requests
 * away (the workflow, then its live version) and only fetched when the card is
 * open. The full canvas is behind a button rather than inline: it is the
 * builder's own view, and a react-flow graph inside an accordion row would own
 * the page it is a detail of.
 */
function WorkflowSteps({
  workflowId,
  providers,
}: {
  workflowId: string
  providers: string[]
}) {
  const [canvasOpen, setCanvasOpen] = useState(false)
  const workflow = useQuery({
    queryKey: ["workflows", workflowId],
    queryFn: () => getWorkflow(workflowId),
    staleTime: 60_000,
  })
  const versionId = workflow.data?.active_version_id ?? workflow.data?.draft_version_id ?? null
  const version = useQuery({
    queryKey: ["workflows", workflowId, "version", versionId],
    queryFn: () => getVersionJson(workflowId, versionId!),
    enabled: Boolean(versionId),
    staleTime: 60_000,
  })

  const document = version.data as WorkflowJson | undefined
  const steps = Array.isArray(document?.steps) ? document.steps : []

  return (
    <div className="flex flex-col gap-3 text-sm">
      {version.isLoading || workflow.isLoading ? (
        <p className="text-xs text-on-surface-variant">Reading its steps…</p>
      ) : steps.length === 0 ? (
        <p className="text-xs text-on-surface-variant">
          It has no steps saved yet — open it from the app once this is created.
        </p>
      ) : (
        <ol className="flex items-stretch gap-1 overflow-x-auto pb-1">
          {steps.map((step, index) => {
            const ref = String(step.capabilityRef ?? "")
            const provider = ref.startsWith("connector.") ? ref.split(".")[1] : null
            return (
              <li key={String(step.id ?? index)} className="flex items-center gap-1">
                <div className="flex w-24 shrink-0 flex-col items-center gap-1.5 rounded-lg bg-surface-container px-2 py-2 text-center">
                  <span className="flex size-7 items-center justify-center rounded-md border border-outline-variant/60 bg-card">
                    {provider ? (
                      <ConnectorIcon connector={provider} size={14} />
                    ) : (
                      <Waypoints className="size-3.5 text-on-surface-variant" />
                    )}
                  </span>
                  <span className="line-clamp-2 text-[11px] leading-tight text-on-surface">
                    {String(step.name ?? ref) || `Step ${index + 1}`}
                  </span>
                </div>
                {index < steps.length - 1 ? (
                  <ChevronRight className="size-3.5 shrink-0 text-on-surface-variant/40" />
                ) : null}
              </li>
            )
          })}
        </ol>
      )}

      <div className="flex flex-wrap items-center gap-3">
        <span className="text-xs text-on-surface-variant">
          {steps.length > 0 ? `${steps.length} steps` : "Already built"}
          {providers.length > 0 ? ` · uses ${providers.join(", ")}` : ""}
          {" · nothing to set up here"}
        </span>
        {document ? (
          <Button
 variant="ghost"
            size="sm"
            className="ml-auto"
            onClick={() => setCanvasOpen(true)}
          >
            <Maximize2 />
            View full workflow
          </Button>
        ) : null}
      </div>

      {document ? (
        <Dialog open={canvasOpen} onOpenChange={setCanvasOpen}>
          <DialogContent
            className="max-w-[calc(100%-2rem)] gap-3 sm:max-w-5xl"
            overlayClassName="supports-backdrop-filter:backdrop-blur-none"
          >
            <DialogTitle className="text-title-md text-on-surface">
              {workflow.data?.name ?? "Workflow"}
            </DialogTitle>
            {/* The builder's own canvas, read-only: no connect handler, no edit
                instructions, and no requirements passed — this is "look at it",
                not "work on it". */}
            <div className="h-[65vh] overflow-hidden rounded-xl border border-outline-variant">
              <FlowCanvas
                workflow={document}
                setupRequirementRefs={new Set()}
                missingRequirements={[]}
              />
            </div>
          </DialogContent>
        </Dialog>
      ) : null}
    </div>
  )
}

/** The copy a section made, from the app's own setup view. Read only when the
 *  part does not already know it. */
async function sectionWorkflowId(appId: string, sectionId: string): Promise<string | null> {
  const sections = await getAppSetup(appId)
  return sections.find((row) => row.section_id === sectionId)?.workflow_id ?? null
}

export type PartState = "ready" | "configured" | "needs" | "error"

/** One rule for "is this part done", read by the accordion, the Next button
 *  and the review step — so they can never disagree. */
export function statusOf(part: DraftPart): PartState {
  if (part.error) return "error"
  if (part.source.kind === "workflow") return "ready"
  if (part.configured || part.asks.length === 0) return "configured"
  return "needs"
}

const PART_STATUS: Record<PartState, { label: string; className: string }> = {
  ready: {
    label: "No setup needed",
    className: "text-emerald-600 dark:text-emerald-400",
  },
  configured: {
    label: "Configured",
    className: "text-emerald-600 dark:text-emerald-400",
  },
  needs: {
    label: "Needs configuration",
    className: "text-amber-600 dark:text-amber-400",
  },
  error: {
    label: "Can't be set up",
    className: "text-amber-600 dark:text-amber-400",
  },
}

function PartStatus({
  status,
  className,
}: {
  status: PartState
  className?: string
}) {
  const meta = PART_STATUS[status]
  const Icon = status === "needs" || status === "error" ? AlertCircle : CheckCircle2
  return (
    <span className={cn("flex shrink-0 items-center gap-1.5 text-xs", meta.className, className)}>
      <Icon className="size-3.5" />
      {meta.label}
    </span>
  )
}

// ── ④ Connect ───────────────────────────────────────────────────────────────

/**
 * The accounts this app will need, and whether they are linked.
 *
 * Two sources, because the two kinds of part know different things. A workflow
 * you own has real readiness — the server can say exactly which credentials are
 * missing. A template has not been instantiated yet, so all that is knowable is
 * the connectors it declares, checked against your connected list. Both are
 * shown; neither is invented.
 */
export function StepConnect({ draft }: StepProps) {
  const integrations = useIntegrations()
  const workflowIds = draft.parts
    .filter((part) => part.source.kind === "workflow")
    .map((part) => (part.source as { kind: "workflow"; id: string }).id)

  const readiness = useQueries({
    queries: workflowIds.map((id) => ({
      queryKey: ["workflows", id, "readiness"],
      queryFn: () => getReadiness(id),
      staleTime: 15_000,
    })),
  })

  const connectedSlugs = new Set(
    (integrations.data?.items ?? [])
      .filter((row) => row.status === "connected")
      .map((row) => row.connector),
  )

  /** slug → which parts want it. Two parts on Tally is one thing to connect. */
  const needed = new Map<string, { label: string; used: string[] }>()
  for (const part of draft.parts) {
    for (const provider of part.providers) {
      const entry = needed.get(provider) ?? { label: provider, used: [] }
      if (!entry.used.includes(part.name)) entry.used.push(part.name)
      needed.set(provider, entry)
    }
  }
  // Readiness names them more precisely (and with a human label), so it wins
  // where it has an opinion.
  readiness.forEach((query) => {
    for (const connection of query.data?.connections ?? []) {
      const slug = connection.provider_ref.split(":").pop() ?? connection.provider_ref
      const entry = needed.get(slug) ?? { label: connection.label, used: [] }
      entry.label = connection.label
      needed.set(slug, entry)
    }
  })

  const rows = [...needed.entries()]
  const outstanding = rows.filter(([slug]) => !connectedSlugs.has(slug))

  return (
    <div className="flex flex-col gap-4">
      <p className="text-body-sm text-on-surface-variant">
        Asked once, however many parts use them. You can skip this — the app simply won&apos;t
        run until they are all in.
      </p>

      {rows.length === 0 ? (
        <Empty text="Nothing to connect — none of these parts need an outside account." />
      ) : (
        <ul className="flex flex-col divide-y divide-outline-variant/70 overflow-hidden rounded-xl border border-outline-variant bg-card">
          {rows.map(([slug, entry]) => {
            const connected = connectedSlugs.has(slug)
            return (
              <li key={slug} className="flex items-center gap-3 px-4 py-3">
                <span className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-outline-variant bg-surface-container">
                  <ConnectorIcon connector={slug} size={15} />
                </span>
                <span className="flex min-w-0 flex-col">
                  <span className="truncate text-sm capitalize text-on-surface">
                    {entry.label}
                  </span>
                  {entry.used.length > 0 ? (
                    <span className="truncate text-xs text-on-surface-variant">
                      used by {entry.used.join(", ")}
                    </span>
                  ) : null}
                </span>
                {connected ? (
                  <span className="ml-auto flex shrink-0 items-center gap-1.5 text-xs text-emerald-600 dark:text-emerald-400">
                    <Check className="size-3.5" />
                    Connected
                  </span>
                ) : (
                  <Button
 asChild
                    size="sm"
                    variant="outline"
                    className="ml-auto shrink-0"
                    /* The draft is in sessionStorage and this remembers where to
                       come back to, so an OAuth round trip returns here with
                       every step still filled in. */
                    onClick={rememberReturn}>
                    <Link href={`/integrations?connect=${encodeURIComponent(slug)}`}>
                      Connect
                    </Link>
                  </Button>
                )}
              </li>
            )
          })}
        </ul>
      )}

      {outstanding.length > 0 ? (
        <p className="text-xs text-on-surface-variant">
          {outstanding.length} still to connect. Creating the app now is fine — it stays a
          draft until they are done.
        </p>
      ) : null}
    </div>
  )
}

// ── ⑤ Review ────────────────────────────────────────────────────────────────

export function StepReview({
  draft,
  onEdit,
  onBack,
  onSubmit,
  submitting,
  onRename,
  onRemovePart,
  onReorder,
  editingLive = false,
}: {
  draft: AppDraft
  /** The app already exists and is live: everything here is saved as it is
   *  made, so the last button closes the flow rather than creating anything. */
  editingLive?: boolean
  onEdit: (step: number) => void
  onBack: () => void
  onSubmit: () => void
  submitting: boolean
  onRename: () => void
  onRemovePart: (key: string) => void
  onReorder: (from: string, to: string) => void
}) {
  const integrations = useIntegrations()
  const connectedSlugs = new Set(
    (integrations.data?.items ?? [])
      .filter((row) => row.status === "connected")
      .map((row) => row.connector),
  )
  const accounts = [...new Set(draft.parts.flatMap((part) => part.providers))]
  const missing = accounts.filter((slug) => !connectedSlugs.has(slug))

  // A part built from a plan carries its steps; one that is an existing
  // workflow does not, so its saved version is read the same way the Configure
  // step reads it — cached from there in the common case.
  const workflowParts = draft.parts.filter((part) => part.source.kind === "workflow")
  const versions = useQueries({
    queries: workflowParts.map((part) => ({
      queryKey: ["workflows", (part.source as { id: string }).id, "steps"],
      queryFn: async () => {
        const id = (part.source as { id: string }).id
        const workflow = await getWorkflow(id)
        const versionId = workflow.active_version_id ?? workflow.draft_version_id
        if (!versionId) return [] as Step[]
        const document = (await getVersionJson(id, versionId)) as unknown as WorkflowJson
        return (document.steps ?? []).map((step, index) => {
          const ref = String(step.capabilityRef ?? "")
          return {
            key: String(step.id ?? index),
            label: String(step.name ?? ref) || `Step ${index + 1}`,
            provider: ref.startsWith("connector.") ? ref.split(".")[1] : null,
          }
        })
      },
      staleTime: 60_000,
    })),
  })
  const stepsByPart = new Map<string, Step[]>()
  workflowParts.forEach((part, index) => {
    stepsByPart.set(part.key, versions[index]?.data ?? [])
  })

  const overviewApp = {
    id: "draft",
    name: draft.name,
    description: draft.description || null,
    icon: draft.icon,
    accent: draft.accent,
    parts: draft.parts.map((part) => {
      const status = statusOf(part)
      return {
        key: part.key,
        name: part.name,
        // A plan carries its own steps; an existing workflow's come from the
        // version read above.
        steps: stepsByPart.get(part.key) ?? stepsOf(part.operations),
        providers: part.providers,
        stages: part.stages,
        columns: part.columns,
        status: {
          label: PART_STATUS[status].label,
          tone:
            status === "needs" || status === "error" ? ("warn" as const) : ("ok" as const),
        },
        error: part.error,
        answered: part.asks
          .filter((ask) => (part.values[ask.key] ?? "").trim())
          .map((ask) => ({ label: ask.question, value: part.values[ask.key] })),
      }
    }),
  }

  return (
    <div className="flex flex-col gap-5">
      <AppOverviewHeader
        mode="edit"
        app={overviewApp}
        action={
          <CreateButton
            draft={draft}
            submitting={submitting}
            onSubmit={onSubmit}
            editingLive={editingLive}
          />
        }
        note={
          missing.length > 0
            ? `${missing.length} account${missing.length === 1 ? "" : "s"} still to connect — it stays a draft until then.`
            : "Nothing runs until you switch it on."
        }
        onRename={onRename}
      />

      <AppOverviewParts
        mode="edit"
        app={overviewApp}
        onEditPart={() => onEdit(2)}
        onRemovePart={onRemovePart}
        onReorder={onReorder}
      />

      {missing.length > 0 ? (
        <div className="flex flex-col gap-1.5 rounded-xl border border-outline-variant bg-surface-container/50 p-4">
          <span className="ui-label">Still to do after creating</span>
          <p className="text-sm text-on-surface-variant">
            Connect {missing.join(", ")} — then switch the app on.
          </p>
          <button
            type="button"
            onClick={() => onEdit(3)}
            className="self-start text-xs text-primary hover:underline"
          >
            Connect them now instead
          </button>
        </div>
      ) : null}

      <div className="flex flex-wrap items-center gap-3 border-t border-outline-variant pt-4">
        <Button variant="ghost" onClick={onBack}>
          ‹ Back
        </Button>
        <CreateButton
          draft={draft}
          submitting={submitting}
          onSubmit={onSubmit}
          editingLive={editingLive}
          className="ml-auto"
        />
      </div>
    </div>
  )
}

/** The same action in the header and the footer — one component so the two can
 *  never disagree about its label or when it is disabled. */
function CreateButton({
  draft,
  submitting,
  onSubmit,
  editingLive = false,
  className,
}: {
  draft: AppDraft
  submitting: boolean
  onSubmit: () => void
  editingLive?: boolean
  className?: string
}) {
  const verb = editingLive ? "Done" : draft.clone ? "Install app" : "Create app"
  return (
    <Button
 className={className}
      onClick={onSubmit}
      disabled={submitting || draft.parts.length === 0}>
      {submitting ? <Spinner /> : null}
      {submitting ? (editingLive ? "Saving…" : draft.clone ? "Installing…" : "Creating…") : verb}
    </Button>
  )
}

// ── shared bits ─────────────────────────────────────────────────────────────

function SkeletonGrid() {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {Array.from({ length: 4 }).map((_, index) => (
        <div
          key={index}
          className="h-20 animate-pulse rounded-xl border border-outline-variant bg-surface-container"
        />
      ))}
    </div>
  )
}

function Empty({ text }: { text: string }) {
  return (
    <p className="rounded-xl border border-dashed border-outline-variant px-4 py-6 text-center text-sm text-on-surface-variant">
      {text}
    </p>
  )
}

export type { DraftPart }
