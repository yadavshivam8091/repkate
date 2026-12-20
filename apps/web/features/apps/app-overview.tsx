"use client"

import { GripVertical, Pencil, TriangleAlert, X } from "lucide-react"

import { AppGlyph } from "@/components/ui/app-glyph"
import { Button } from "@/components/ui/button"
import { AppFlow, type Step } from "@/features/apps/app-flow"
import { Providers } from "@/features/apps/create/sources"
import { rowTone } from "@/lib/row-tone"
import { cn } from "@/lib/utils"

/**
 * An app, described: what it is, what is in it, what it needs.
 *
 * ONE component for two screens that were saying the same things twice — the
 * marketplace listing (read-only, ends in Install) and the create wizard's last
 * step (editable, ends in Create). Every difference between them turned out to
 * be a permission on the same block rather than different content, which is why
 * this is one file with a `mode` rather than a shared child between two.
 *
 * What it deliberately does NOT own: the rail (Accounts it uses · How it works
 * · What's included) and the screen preview. Those belong to the listing, where
 * the app exists and can be previewed; the wizard has a whole Connect step for
 * accounts and nothing to preview yet. The caller renders them beside this.
 */

export type OverviewPart = {
  key: string
  name: string
  /** What this part IS — a step-by-step procedure, or an assistant that
   *  decides at run time. The two behave differently enough that a person
   *  reading the app has to be able to tell them apart at a glance. */
  kind?: "workflow" | "agent_workflow"
  /** Already resolved — a plan's operations, or a saved workflow's own steps. */
  steps: Step[]
  providers: string[]
  /** Stage labels and column headings, when the app has been designed. Absent
   *  for a from-scratch app: specs are authored by each workflow's publish. */
  stages?: string[]
  columns?: string[]
  /** Answers worth showing back, as "question → value". */
  answered?: Array<{ label: string; value: string }>
  status?: { label: string; tone: "ok" | "warn" }
  error?: string | null
}

export type OverviewApp = {
  id: string
  name: string
  description: string | null
  icon?: string | null
  accent?: string | null
  parts: OverviewPart[]
}

/**
 * Identity and the numbers: tile, name, description, the action, stat strip.
 *
 * Separate from the parts list because the two screens place them differently
 * — the listing runs this across the full page with a rail beside the parts
 * below it, the wizard stacks both. Bundled together, the listing's Install
 * ended up squeezed into a column beside the rail, which is what gave the two
 * screens different-looking headers.
 */
export function AppOverviewHeader({
  app,
  mode,
  action,
  note,
  onRename,
}: {
  app: OverviewApp
  mode: "view" | "edit"
  /** The primary button — Install, or Create. Owned by the caller because what
   *  it does and when it is disabled are the caller's business. */
  action?: React.ReactNode
  /** One line under the action: what still needs doing. */
  note?: React.ReactNode
  onRename?: () => void
}) {
  const editable = mode === "edit"
  const steps = app.parts.reduce((sum, part) => sum + part.steps.length, 0)
  const accounts = [...new Set(app.parts.flatMap((part) => part.providers))]

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex min-w-0 items-start gap-3">
          <AppGlyph app={app} size="xl" />
          <div className="min-w-0">
            <h2 className="flex items-center gap-2 truncate text-headline-sm text-on-surface">
              {app.name}
              {editable && onRename ? (
                <button
                  type="button"
                  onClick={onRename}
                  title="Edit name"
                  className="text-on-surface-variant transition-colors hover:text-on-surface"
                >
                  <Pencil className="size-3.5" />
                  <span className="sr-only">Edit name</span>
                </button>
              ) : null}
            </h2>
            {app.description ? (
              <p className="mt-0.5 max-w-xl text-body-sm text-on-surface-variant">
                {app.description}
              </p>
            ) : null}
          </div>
        </div>
        {action ? (
          <div className="flex flex-col items-start gap-1.5 sm:items-end">
            {action}
            {note ? (
              <p className="max-w-56 text-xs text-on-surface-variant sm:text-right">{note}</p>
            ) : null}
          </div>
        ) : null}
      </div>

      <dl className="grid gap-px overflow-hidden rounded-xl border border-outline-variant bg-outline-variant/70 sm:grid-cols-2 lg:grid-cols-4">
        {[
          {
            value: String(app.parts.length),
            label: app.parts.length === 1 ? "Part" : "Parts",
          },
          { value: steps > 0 ? String(steps) : "—", label: "Steps" },
          {
            value: String(accounts.length),
            label: accounts.length === 1 ? "Account" : "Accounts",
          },
        ].map((cell) => (
          <div key={cell.label} className="bg-card px-4 py-3">
            <dd className="text-metric text-on-surface">{cell.value}</dd>
            <dt className="ui-label">{cell.label}</dt>
          </div>
        ))}
        <div className="flex flex-col gap-2 bg-card px-4 py-3">
          <dt className="ui-label">Works with</dt>
          <dd>
            {accounts.length === 0 ? (
              <span className="text-xs text-on-surface-variant">—</span>
            ) : (
              <Providers providers={accounts} max={5} size={7} />
            )}
          </dd>
        </div>
      </dl>

    </div>
  )
}

/**
 * What's in it: one boxed pipeline per part, the same drawing on both screens.
 *
 * Edit mode adds the handles — grip, pencil, remove — and a status chip;
 * nothing else about a part changes between the two, which is the whole reason
 * this is one component.
 */
export function AppOverviewParts({
  app,
  mode,
  onEditPart,
  onRemovePart,
  onReorder,
}: {
  app: OverviewApp
  mode: "view" | "edit"
  onEditPart?: (key: string) => void
  onRemovePart?: (key: string) => void
  onReorder?: (from: string, to: string) => void
}) {
  const editable = mode === "edit"
  const broken = app.parts.filter((part) => part.error)

  return (
    <div className="flex flex-col gap-5">
      {broken.length > 0 ? (
        <div className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 p-3 text-sm">
          <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-500" />
          <span>
            {broken.map((part) => part.name).join(", ")} can&apos;t be set up right now and will
            be left out.
          </span>
        </div>
      ) : null}

      <div className="flex flex-col gap-3">
        {/* The label only in edit mode. In view mode the parts column sits
            beside a rail whose own headings live INSIDE its card, so a label
            outside this column pushed its first card a line lower than the
            rail's — the two column tops stopped agreeing. */}
        {editable ? (
          <span className="ui-label">
            What&apos;s in it{app.parts.length > 1 ? " · drag to reorder" : ""}
          </span>
        ) : null}

        {app.parts.map((part) => (
          <div
            key={part.key}
            onDragOver={
              editable && onReorder
                ? (event) => {
                    const from = event.dataTransfer.getData("text/plain")
                    if (!from || from === part.key) return
                    event.preventDefault()
                    onReorder(from, part.key)
                  }
                : undefined
            }
          >
            {/* The SAME pipeline the app listing draws — boxed steps with brand
                logos, left to right. The header above it is where the two modes
                differ, and it is passed in rather than branched on here. */}
            <AppFlow
              steps={part.steps}
              stages={part.stages}
              columns={part.columns}
              header={
                <div className="flex flex-wrap items-center gap-2.5">
                  {editable && onReorder ? (
                    <span
                      draggable
                      onDragStart={(event) => {
                        event.dataTransfer.setData("text/plain", part.key)
                        event.dataTransfer.effectAllowed = "move"
                      }}
                      title="Drag to reorder"
                      className="cursor-grab text-on-surface-variant/60 transition-colors hover:text-on-surface active:cursor-grabbing"
                    >
                      <GripVertical className="size-4" />
                    </span>
                  ) : null}

                  <span
                    className={cn(
                      "flex size-7 shrink-0 items-center justify-center rounded-md",
                      rowTone(part.key),
                    )}
                  >
                    <span className="text-[10px] font-semibold">
                      {part.name.trim().slice(0, 2).toUpperCase() || "??"}
                    </span>
                  </span>

                  <span className="min-w-0 truncate text-sm font-medium text-on-surface">
                    {part.name}
                  </span>

                  {/* Says which of the two kinds this is, in the user's words.
                      Without it every part read the same, and an assistant
                      (which decides at run time and can cost money per run)
                      was indistinguishable from a fixed procedure. */}
                  <span
                    className={cn(
                      "shrink-0 rounded-full border px-2 py-0.5 text-[10px] font-medium",
                      part.kind === "agent_workflow"
                        ? "border-primary/40 bg-primary/10 text-primary"
                        : "border-outline-variant text-on-surface-variant",
                    )}
                  >
                    {part.kind === "agent_workflow" ? "Assistant" : "Step by step"}
                  </span>

                  {editable && onEditPart ? (
                    <button
                      type="button"
                      onClick={() => onEditPart(part.key)}
                      title="Edit this part"
                      className="text-on-surface-variant transition-colors hover:text-on-surface"
                    >
                      <Pencil className="size-3.5" />
                      <span className="sr-only">Edit {part.name}</span>
                    </button>
                  ) : null}

                  <Providers providers={part.providers} className="ml-1" />

                  {part.status ? (
                    <span
                      className={cn(
                        "ml-auto text-xs",
                        part.status.tone === "ok"
                          ? "text-emerald-600 dark:text-emerald-400"
                          : "text-amber-600 dark:text-amber-400",
                      )}
                    >
                      {part.status.label}
                    </span>
                  ) : (
                    <span className="ui-label ml-auto">
                      {part.steps.length} {part.steps.length === 1 ? "step" : "steps"}
                    </span>
                  )}

                  {editable && onRemovePart ? (
                    <Button
 variant="ghost"
                      size="icon"
                      className="size-7"
                      onClick={() => onRemovePart(part.key)}
                      title={`Remove ${part.name}`}
                    >
                      <X />
                      <span className="sr-only">Remove {part.name}</span>
                    </Button>
                  ) : null}
                </div>
              }
            />

            {part.answered && part.answered.length > 0 ? (
              <ul className="mt-1.5 flex flex-col gap-0.5 pl-4">
                {part.answered.map((entry) => (
                  <li key={entry.label} className="text-xs text-on-surface-variant">
                    {entry.label} <span className="text-on-surface">{entry.value}</span>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  )
}
