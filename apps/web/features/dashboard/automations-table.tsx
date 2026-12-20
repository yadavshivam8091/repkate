"use client"

import { useState } from "react"
import Link from "next/link"
import { Bot, MoreHorizontal, Pause, Play, SquarePen, Waypoints, Zap } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { TopWorkflow } from "@/lib/api/dashboard"
import { useWorkflowActions } from "@/features/workflow/use-workflow-actions"
import { rowTone } from "@/lib/row-tone"
import { cn } from "@/lib/utils"

/**
 * "What's running, and is any of it unhealthy?" — workflows and agents in ONE
 * table, because that question does not care which kind a row is. The sidebar
 * keeps them as separate collections (you BROWSE them apart); monitoring
 * combines them.
 *
 * Column headers are deliberately type-neutral. `RUNS` would be false for an
 * agent, which has tasks; `TRIGGER` is workflow jargon that does not describe
 * an @mention. Generic headers beat headers that change under you as you
 * toggle the filter.
 */

type Kind = "workflow" | "agent"

/** The row shape this table renders. `trigger`, `lastActive` and `status` now
 *  come from the API; `kind` does not yet — everything is a workflow until
 *  agents land, which is why the filter hides itself. */
export type AutomationRow = TopWorkflow & {
  kind?: Kind
}

/** The workflow badge the API sends → the three states this column shows.
 *  `live_editing` is live with unpublished edits: still running, so it reads
 *  Active here rather than inventing a fourth pill nobody asked for. */
const STATUS_FROM_BADGE: Record<string, "active" | "paused" | "draft"> = {
  live: "active",
  live_editing: "active",
  draft: "draft",
  paused: "paused",
  archived: "paused",
}

/** "schedule" → "Schedule". Unknown sources pass through capitalised rather
 *  than being dropped, so a new trigger type shows up instead of vanishing. */
function triggerLabel(trigger: string | null | undefined): string | null {
  if (!trigger) return null
  return trigger.charAt(0).toUpperCase() + trigger.slice(1).replace(/_/g, " ")
}

const FILTERS = [
  { id: "all", label: "All" },
  { id: "workflow", label: "Workflows" },
  { id: "agent", label: "Agents" },
] as const

type Filter = (typeof FILTERS)[number]["id"]

const KIND_ICON: Record<Kind, typeof Waypoints> = {
  workflow: Waypoints,
  agent: Bot,
}


export function AutomationsTable({ rows }: { rows: AutomationRow[] }) {
  const [filter, setFilter] = useState<Filter>("all")
  // The toggle only earns its space once there is something to toggle
  // BETWEEN — with workflows alone it would be three tabs, two of them dead.
  const hasAgents = rows.some((row) => row.kind === "agent")
  const shown = filter === "all" ? rows : rows.filter((row) => (row.kind ?? "workflow") === filter)

  return (
    <section className="card-raised rounded-xl bg-card border border-outline-variant">
      <header className="flex flex-wrap items-center gap-3 px-4 py-3">
        <h2 className="ui-panel-title">Active automations</h2>

        {hasAgents ? (
          <div className="flex items-center gap-0.5 rounded-lg bg-surface-container p-0.5">
            {FILTERS.map((entry) => (
              <button
                key={entry.id}
                type="button"
                onClick={() => setFilter(entry.id)}
                className={cn(
                  "rounded-md px-2.5 py-1 text-xs font-medium transition-colors",
                  filter === entry.id
                    ? "bg-surface-bright text-on-surface shadow-sm"
                    : "text-on-surface-variant hover:text-on-surface",
                )}
              >
                {entry.label}
              </button>
            ))}
          </div>
        ) : null}

        <Link
          href="/workflows"
          className="ml-auto text-xs font-medium text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline"
        >
          View all →
        </Link>
      </header>

      {shown.length === 0 ? (
        <p className="px-4 pb-4 text-sm text-on-surface-variant">
          Nothing running yet.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="ui-label border-y border-outline-variant/70 bg-surface-container/50">
                <th className="px-4 py-2 text-left font-medium">Name</th>
                <th className="px-3 py-2 text-left font-medium">Trigger</th>
                <th className="px-3 py-2 text-right font-medium">Activity</th>
                <th className="px-3 py-2 text-right font-medium">Success</th>
                <th className="px-3 py-2 text-left font-medium">Last active</th>
                <th className="px-3 py-2 text-left font-medium">Status</th>
                <th className="px-4 py-2 text-right font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((row) => (
                <AutomationTableRow key={row.id} row={row} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function AutomationTableRow({ row }: { row: AutomationRow }) {
  const actions = useWorkflowActions(row.id, row.name)
  const kind: Kind = row.kind ?? "workflow"
  const Icon = KIND_ICON[kind]
  const status = STATUS_FROM_BADGE[row.status ?? ""] ?? "active"
  const paused = status === "paused"
  const draft = status === "draft"

  return (
    <tr
      // The whole row opens the workflow. Buttons and links inside stop the
      // event, so an action click never also navigates.
      onClick={actions.openDetail}
      className={cn(
        "cursor-pointer border-b border-outline-variant/50 last:border-b-0 hover:bg-surface-container/40",
        paused && "opacity-60",
        actions.busy && "pointer-events-none opacity-50",
      )}
    >
      <td className="px-4 py-2.5">
        <Link
          href={`/workflows/${row.id}`}
          className="group/name flex items-center gap-2.5 font-medium text-on-surface"
        >
          <span
            className={cn(
              "flex size-6 shrink-0 items-center justify-center rounded-md",
              rowTone(row.id),
            )}
          >
            <Icon className="size-3.5" />
          </span>
          <span className="truncate group-hover/name:underline">{row.name}</span>
        </Link>
      </td>
      <td className="px-3 py-2.5 text-on-surface-variant">
        {triggerLabel(row.trigger) ?? "—"}
      </td>
      <td className="px-3 py-2.5 text-right tabular-nums text-on-surface">
        {row.runs > 0 ? row.runs.toLocaleString() : "—"}
      </td>
      <td className="px-3 py-2.5 text-right">
        <SuccessRate value={row.successRate} hasRuns={row.runs > 0} />
      </td>
      <td className="px-3 py-2.5 text-on-surface-variant">{row.lastActive ?? "—"}</td>
      <td className="px-3 py-2.5">
        <StatusPill status={status} />
      </td>
      <td className="px-4 py-2.5">
        <div
          className="flex items-center justify-end gap-0.5"
          onClick={(event) => event.stopPropagation()}
        >
          {actions.dialog}
          {/* Zap, not Play, for "run now": a paused row needs Play for RESUME,
              and one glyph meaning both "fire once" and "put it back on its
              schedule" is two very different consequences behind one click. */}
          <RowAction
            icon={Zap}
            label={kind === "agent" ? "Try it" : "Run now"}
            onClick={actions.runNow}
          />
          {/* Edit opens the BUILDER, which lives at the workflow's sticky chat
              session — not /workflows/{id}, which is the read-only detail page
              the row click already goes to. */}
          <RowAction
            icon={SquarePen}
            label="Edit"
            onClick={actions.edit}
          />
          {draft ? (
            <span className="inline-flex size-7 items-center justify-center text-on-surface-variant/40">
              —
            </span>
          ) : (
            <RowAction
              icon={paused ? Play : Pause}
              label={paused ? "Resume" : "Pause"}
              onClick={paused ? actions.resume : actions.pause}
            />
          )}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button
 variant="ghost"
                size="icon"
                className="size-7 text-on-surface-variant"
                aria-label="More">
                <MoreHorizontal />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-44">
              <DropdownMenuItem asChild>
                <Link href={actions.runsHref}>
                  {kind === "agent" ? "View conversations" : "View runs"}
                </Link>
              </DropdownMenuItem>
              <DropdownMenuItem asChild>
                <Link href={actions.detailHref}>Open workflow</Link>
              </DropdownMenuItem>
              {/* "Duplicate" used to sit here doing nothing — there is no clone
                  endpoint in the API. Removed rather than left inert. */}
              <DropdownMenuSeparator />
              {/* Destructive lives here, never as a bare icon one slot from
                  Edit. */}
              <DropdownMenuItem
                variant="destructive"
                onSelect={(event) => {
                  event.preventDefault()
                  void actions.archive(row.name)
                }}
              >
                Archive
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </td>
    </tr>
  )
}

function RowAction({
  icon: Icon,
  label,
  href,
  onClick,
}: {
  icon: typeof Zap
  label: string
  href?: string
  onClick?: () => void
}) {
  const button = (
    <Button
 variant="ghost"
      size="icon"
      className="size-7 text-on-surface-variant"
      aria-label={label}
      onClick={onClick}
      asChild={!!href}>
      {href ? (
        <Link href={href}>
          <Icon />
        </Link>
      ) : (
        <Icon />
      )}
    </Button>
  )

  return (
    <Tooltip>
      <TooltipTrigger asChild>{button}</TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}

/** Green healthy, amber below 90, red below 70 — the reference colours every
 *  rate, and on a scanning column the green is what lets the amber register as
 *  an exception rather than just "another number". */
function SuccessRate({ value, hasRuns }: { value: number; hasRuns: boolean }) {
  if (!Number.isFinite(value) || value <= 0) {
    // 0% and "hasn't run yet" are different facts. A workflow with runs but no
    // successes is a real 0%; one with no runs at all has no rate to report,
    // and colouring that red would accuse it of failing.
    return (
      <span className={hasRuns ? "font-medium text-rose-600 dark:text-rose-400" : "text-on-surface-variant"}>
        {hasRuns ? "0%" : "Not run yet"}
      </span>
    )
  }
  return (
    <span
      className={cn(
        "tabular-nums font-medium",
        value < 70
          ? "text-rose-600 dark:text-rose-400"
          : value < 90
            ? "text-amber-600 dark:text-amber-500"
            : "text-emerald-600 dark:text-emerald-400",
      )}
    >
      {value.toFixed(1)}%
    </span>
  )
}

/** Tinted pill, as in the reference — a green wash for Active rather than a
 *  neutral chip with a coloured dot. The status column is the one place a
 *  glance should resolve without reading. */
function StatusPill({ status }: { status: "active" | "paused" | "draft" }) {
  const meta = {
    active: {
      label: "Active",
      tone: "bg-emerald-50 text-emerald-700 dark:bg-emerald-500/15 dark:text-emerald-400",
    },
    paused: {
      label: "Paused",
      tone: "bg-amber-50 text-amber-700 dark:bg-amber-500/15 dark:text-amber-500",
    },
    draft: {
      label: "Draft",
      tone: "bg-surface-container text-on-surface-variant",
    },
  }[status]

  return (
    <span
      className={cn(
        "inline-flex items-center rounded-md px-2 py-0.5 text-xs font-medium",
        meta.tone,
      )}
    >
      {meta.label}
    </span>
  )
}
