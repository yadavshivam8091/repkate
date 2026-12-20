"use client"

import { useQueries, useQuery } from "@tanstack/react-query"
import { Check, TriangleAlert, Workflow } from "lucide-react"

import { ConnectorIcon } from "@/components/ui/connector-icon"
import {
  getTemplateCard,
  getTemplatePreview,
  listTemplates,
  type TemplateListItemOut,
  type TemplatePreviewOut,
} from "@/lib/api/templates"
import { listWorkflows, type WorkflowListItem } from "@/lib/api/workflows"
import { useTemplates } from "@/lib/hooks/queries"
import { cn } from "@/lib/utils"
import type { DraftPart } from "@/features/apps/create/draft"

/**
 * The things an app can be made of, and one row that renders any of them.
 *
 * Shared so the create wizard (multi-select) and "add one section to an
 * existing app" (single) cannot disagree about what exists or what it costs —
 * an earlier pair of hand-rolled pickers drifted within a day, one of them
 * knowing that two thirds of catalogued templates no longer validate and the
 * other not.
 */

/** Rows previewed at once. Each preview is a request, so this bounds them. */
const PREVIEW_LIMIT = 8

export function useSources(search: string) {
  const workflows = useQuery({
    queryKey: ["workflows", "for-app"],
    queryFn: () => listWorkflows({ limit: 100 }),
    staleTime: 30_000,
  })
  const templates = useTemplates({ limit: 100 })

  const needle = search.trim().toLowerCase()
  const matches = (text: string) => needle === "" || text.toLowerCase().includes(needle)

  const workflowRows = (workflows.data?.items ?? []).filter((row) => matches(row.name))
  const templateRows = (templates.data?.items ?? []).filter(
    (row) => matches(row.name) || matches(row.description ?? "") || matches(row.category),
  )

  const categories = new Map<string, number>()
  for (const row of templates.data?.items ?? []) {
    categories.set(row.category, (categories.get(row.category) ?? 0) + 1)
  }

  return {
    loading: workflows.isLoading || templates.isLoading,
    workflowRows,
    templateRows,
    categories,
    totals: {
      workflows: workflows.data?.items.length ?? 0,
      templates: templates.data?.items.length ?? 0,
    },
  }
}

/** Step counts and connector logos for the templates currently on screen. */
export function useTemplatePreviews(rows: TemplateListItemOut[]) {
  const queries = useQueries({
    queries: rows.slice(0, PREVIEW_LIMIT).map((row) => ({
      queryKey: ["templates", row.id, "preview"],
      queryFn: () => getTemplatePreview(row.id),
      staleTime: 5 * 60_000,
    })),
  })
  const byId = new Map<string, TemplatePreviewOut>()
  rows.slice(0, PREVIEW_LIMIT).forEach((row, index) => {
    const data = queries[index]?.data
    if (data) byId.set(row.id, data)
  })
  return byId
}

/**
 * A workflow you already own, as a part.
 *
 * No plan and no questions: it exists, its steps are already saved, and
 * whatever it still needs shows up at the Connect step from its readiness.
 */
export function partFromWorkflow(row: WorkflowListItem): DraftPart {
  return {
    key: `${row.id}:${Math.random().toString(36).slice(2, 8)}`,
    name: row.name,
    source: { kind: "workflow", id: row.id },
    providers: row.providers,
    stepCount: null,
    stepLabels: [],
    operations: [],
    asks: [],
    values: {},
  }
}

/**
 * A template, as a part — fetched at the moment of picking.
 *
 * The CARD is what decides whether a template can be used at all: it validates
 * the document against the live catalog, and a good number of catalogued
 * templates no longer pass. Finding that out here means the wizard can mark the
 * row rather than failing at Create.
 */
export async function partFromTemplate(row: TemplateListItemOut): Promise<DraftPart> {
  const [preview, card] = await Promise.allSettled([
    getTemplatePreview(row.id),
    getTemplateCard(row.id),
  ])
  const previewData = preview.status === "fulfilled" ? preview.value : null
  const cardData = card.status === "fulfilled" ? card.value : null

  return {
    key: `${row.id}:${Math.random().toString(36).slice(2, 8)}`,
    name: row.name,
    source: { kind: "template", id: row.id },
    providers: previewData?.required_connectors ?? [],
    stepCount: previewData?.step_count ?? null,
    stepLabels: previewData?.step_labels ?? [],
    operations: cardData?.operations ?? [],
    // A connection clarification is not a question with a typed answer — it
    // means an account is not linked, which the Connect step handles.
    asks: (cardData?.missing ?? []).filter(
      (item) => item.clarification_type !== "connection",
    ),
    values: {},
    error: cardData
      ? null
      : "This template can't be set up right now — one of its steps is no longer available.",
  }
}

/**
 * Connector logos, capped, with the rest as a count.
 *
 * Four copies of `providers.slice(0, 4)` had grown across the wizard, none of
 * them saying what was cut — a workflow touching seven accounts looked like it
 * touched four. One component, one cap, one honest "+3".
 */
export function Providers({
  providers,
  max = 4,
  size = 5,
  className,
}: {
  providers: string[]
  max?: number
  /** Tailwind size step for the tile — 5 in dense rows, 6-7 in summaries. */
  size?: 5 | 6 | 7
  className?: string
}) {
  if (providers.length === 0) return null
  const shown = providers.slice(0, max)
  const rest = providers.length - shown.length
  const box = { 5: "size-5", 6: "size-6", 7: "size-7" }[size]
  const glyph = { 5: 10, 6: 11, 7: 14 }[size]

  return (
    <span className={cn("flex flex-wrap items-center gap-1.5", className)}>
      {shown.map((provider) => (
        <span
          key={provider}
          title={provider}
          className={cn(
            "flex shrink-0 items-center justify-center rounded border border-outline-variant bg-surface-container",
            box,
          )}
        >
          <ConnectorIcon connector={provider} size={glyph} />
        </span>
      ))}
      {rest > 0 ? (
        <span
          title={providers.slice(max).join(", ")}
          className="text-[10px] tabular-nums text-on-surface-variant"
        >
          +{rest}
        </span>
      ) : null}
    </span>
  )
}

export function SourceRow({
  title,
  subtitle,
  meta,
  providers,
  selected,
  count,
  broken,
  onToggle,
  onAddCopy,
}: {
  title: string
  subtitle?: string | null
  meta: string
  providers: string[]
  selected: boolean
  /** How many copies of this source are in the app — 2 shows as "×2". */
  count?: number
  broken?: boolean
  onToggle: () => void
  /** Only offered once selected: a second copy of the same source. */
  onAddCopy?: () => void
}) {
  return (
    <div
      className={cn(
        "flex flex-col gap-2 rounded-xl border p-3 transition-colors",
        selected
          ? "border-primary/60 bg-primary/[0.04]"
          : "border-outline-variant bg-card hover:border-outline",
      )}
    >
      <button type="button" onClick={onToggle} className="flex items-start gap-2.5 text-left">
        <span
          className={cn(
            "mt-0.5 flex size-4 shrink-0 items-center justify-center rounded border transition-colors",
            selected ? "border-primary bg-primary text-primary-foreground" : "border-outline",
          )}
        >
          {selected ? <Check className="size-3" /> : null}
        </span>
        <span className="min-w-0 flex-1">
          <span className="flex items-center gap-1.5">
            <Workflow className="size-3.5 shrink-0 text-on-surface-variant" />
            <span className="line-clamp-1 text-sm font-medium text-on-surface">{title}</span>
            {count && count > 1 ? (
              <span className="shrink-0 rounded bg-surface-container px-1 text-[10px] text-on-surface-variant">
                ×{count}
              </span>
            ) : null}
          </span>
          {subtitle ? (
            <span className="line-clamp-1 text-xs text-on-surface-variant">{subtitle}</span>
          ) : null}
        </span>
      </button>

      <div className="flex items-center gap-1.5 pl-6.5">
        <Providers providers={providers} />
        <span className="ml-auto text-[10px] capitalize text-on-surface-variant">{meta}</span>
        {selected && onAddCopy ? (
          <button
            type="button"
            onClick={onAddCopy}
            className="text-[10px] text-primary hover:underline"
          >
            + another copy
          </button>
        ) : null}
      </div>

      {broken ? (
        <p className="flex items-start gap-1.5 pl-6.5 text-[11px] text-amber-600 dark:text-amber-400">
          <TriangleAlert className="mt-0.5 size-3 shrink-0" />
          Can&apos;t be set up right now
        </p>
      ) : null}
    </div>
  )
}
