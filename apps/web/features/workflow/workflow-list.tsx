"use client"

import { useEffect, useMemo, useState } from "react"
import Link from "next/link"
import {
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Download,
  MoreHorizontal,
  Pause,
  Play,
  Search,
  Waypoints,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { SearchField } from "@/components/ui/search-field"
import { PageHeading } from "@/components/ui/page-heading"
import { CreateWorkflowButton } from "@/features/workflow/create-workflow-button"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { ViewToggle, useViewMode } from "@/components/ui/view-toggle"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { WorkflowBadge, WorkflowListItem } from "@/lib/api/workflows"
import { relativeTime } from "@/lib/format"
import { useInfiniteWorkflows } from "@/lib/hooks/queries"
import { downloadCsv } from "@/lib/csv"
import { rowTone } from "@/lib/row-tone"
import { statusMeta, WORKFLOW_BADGE_META } from "@/lib/status"
import { cn } from "@/lib/utils"
import { OnboardingScreen } from "@/features/onboarding"
import { useWorkflowActions } from "@/features/workflow/use-workflow-actions"

/**
 * Workflows — laid out to match the reference design: header band, a
 * toolbar of search + three dropdowns + Export inside the panel, then the
 * table, then a numbered footer.
 *
 * KPI cards from the reference are deliberately omitted: three of its four
 * repeat the dashboard's numbers verbatim, so the page would open with figures
 * you had just read one click earlier.
 */

/** Rows per page. */
const PAGE_SIZE = 12

type StatusFilter = "all" | "live" | "draft" | "paused" | "archived"

const STATUS_FILTERS: { key: StatusFilter; label: string }[] = [
  { key: "all", label: "All Status" },
  { key: "live", label: "Live" },
  { key: "draft", label: "Draft" },
  { key: "paused", label: "Paused" },
  { key: "archived", label: "Archived" },
]

type SortKey = "modified" | "name" | "runs" | "success"

const SORTS: { key: SortKey; label: string }[] = [
  { key: "modified", label: "Last Modified" },
  { key: "name", label: "Name" },
  { key: "runs", label: "Most Runs" },
  { key: "success", label: "Success Rate" },
]

const LIVE_BADGES: WorkflowBadge[] = ["live", "live_editing"]

function matchesStatus(wf: WorkflowListItem, filter: StatusFilter): boolean {
  switch (filter) {
    case "live":
      return LIVE_BADGES.includes(wf.badge)
    case "draft":
      return wf.badge === "draft"
    case "paused":
      return wf.badge === "paused"
    // Archived is fetched server-side (see below), so every row in the page
    // already qualifies — filtering again here would double-apply it.
    case "archived":
      return true
    default:
      return true
  }
}

export function WorkflowList() {
  const [query, setQuery] = useState("")
  const [view, setView] = useViewMode("workflows")
  const [status, setStatus] = useState<StatusFilter>("all")
  const [sort, setSort] = useState<SortKey>("modified")
  const [pageIndex, setPageIndex] = useState(0)

  // Archived asks the SERVER, everything else filters the page in the browser.
  // Not a shortcut: archived rows are excluded from the default query entirely,
  // so no amount of client filtering can surface them. Live/Draft/Paused are
  // derived from the badge — which is computed, not a column — so the server
  // cannot filter those.
  const { data, isError, isLoading, hasNextPage, fetchNextPage, isFetchingNextPage } =
    useInfiniteWorkflows({
      limit: PAGE_SIZE,
      status: status === "archived" ? "archived" : undefined,
    })

  const pageCount = data?.pages.length ?? 0
  const total = data?.pages[0]?.total ?? null
  const canGoNext = pageIndex + 1 < pageCount || hasNextPage

  const all = useMemo(
    () => (isError ? [] : (data?.pages.flatMap((page) => page.items) ?? [])),
    [data, isError],
  )
  const pageItems = useMemo(
    () => (isError ? [] : (data?.pages[pageIndex]?.items ?? [])),
    [data, isError, pageIndex],
  )

  // Filtering from a later page would strand you on an empty table — the
  // matches may all live on page 1.
  useEffect(() => {
    setPageIndex(0)
  }, [query, status])

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = pageItems.filter(
      (wf) =>
        matchesStatus(wf, status) &&
        (needle === "" ||
          wf.name.toLowerCase().includes(needle) ||
          // Searching by the tool it touches is how people look for a workflow
          // — "the one that posts to Slack".
          wf.providers.some((provider) => provider.toLowerCase().includes(needle))),
    )
    const sorted = [...filtered]
    switch (sort) {
      case "name":
        sorted.sort((a, b) => a.name.localeCompare(b.name))
        break
      case "runs":
        sorted.sort((a, b) => b.runs - a.runs)
        break
      case "success":
        // Never-finished has NO rate, so it parks at the bottom rather than
        // ranking below a workflow that genuinely fails.
        sorted.sort((a, b) => (b.success_rate ?? -1) - (a.success_rate ?? -1))
        break
      default:
        sorted.sort((a, b) => b.updated_at.localeCompare(a.updated_at))
    }
    return sorted
  }, [pageItems, query, status, sort])

  if (!isLoading && all.length === 0) return <OnboardingScreen />

  const statusLabel =
    STATUS_FILTERS.find((entry) => entry.key === status)?.label ?? "All Status"
  const sortLabel = SORTS.find((entry) => entry.key === sort)?.label ?? "Last Modified"

  return (
    <div className="flex w-full flex-col gap-6 px-6 py-8 md:px-10">
      <PageHeading
        title="Workflows"
        // Not "no code required" — that is landing-page copy, and everyone
        // reading this page has already bought in. A subtitle inside the product
        // should tell you something about YOUR state instead.
        description="Everything running for your team, and what it did last."
        action={
        <div className="flex items-center gap-2">
          {/* Not a button, but it sits in a row of them: same 32px height as
              the default Button beside it, or the row reads as broken. */}
          <span className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-outline-variant bg-card px-3 text-sm text-on-surface-variant">
            <CalendarDays className="size-4" />
            {new Date().toLocaleDateString(undefined, {
              day: "numeric",
              month: "long",
              year: "numeric",
            })}
          </span>
          <CreateWorkflowButton label="Create Workflow"/>
          </div>
        }
      />

      <section className="card-raised overflow-hidden rounded-xl border border-outline-variant bg-card">
        {/* Toolbar INSIDE the panel, as in the reference: search and the
            filters belong to the table they shape. */}
        <div className="flex items-center gap-2 overflow-x-auto px-3 py-3">
          <SearchField
            value={query}
            onChange={setQuery}
            placeholder="Search Workflow…"
            className="min-w-40 flex-1 lg:max-w-72"
          />

          {/* Type filter. Agents do not exist yet, so the second option is
              present but disabled rather than absent — omitting it would make
              this a dropdown with one choice, and inventing agent rows would be
              worse. */}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" className="shrink-0">
                All Workflows
                <ChevronDown className="opacity-60" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              <DropdownMenuCheckboxItem checked>All Workflows</DropdownMenuCheckboxItem>
              <DropdownMenuItem disabled>Agents (coming soon)</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" className="shrink-0">
                {statusLabel}
                <ChevronDown className="opacity-60" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              {STATUS_FILTERS.map((entry) => (
                <DropdownMenuCheckboxItem
                  key={entry.key}
                  checked={status === entry.key}
                  onCheckedChange={() => setStatus(entry.key)}
                >
                  {entry.label}
                </DropdownMenuCheckboxItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>

          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" className="shrink-0">
                {sortLabel}
                <ChevronDown className="opacity-60" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              {SORTS.map((entry) => (
                <DropdownMenuCheckboxItem
                  key={entry.key}
                  checked={sort === entry.key}
                  onCheckedChange={() => setSort(entry.key)}
                >
                  {entry.label}
                </DropdownMenuCheckboxItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>

          <Button
            variant="outline"
            className="ml-auto shrink-0"
            onClick={() => exportCsv(rows)}
            disabled={rows.length === 0}
          >
            <Download />
            Export CSV
          </Button>

          <ViewToggle mode={view} onChange={setView} />
        </div>

        {rows.length === 0 ? (
          <p className="border-t border-outline-variant/70 px-4 py-10 text-center text-sm text-on-surface-variant">
            No workflows match this filter or search.
          </p>
        ) : view === "cards" ? (
          <div className="grid gap-3 border-t border-outline-variant/70 p-3 sm:grid-cols-2 xl:grid-cols-3">
            {rows.map((wf) => (
              <WorkflowCard key={wf.id} wf={wf} />
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="ui-label border-y border-outline-variant/70 bg-surface-container/50">
                  <th className="px-4 py-2.5 text-left">Workflow Name</th>
                  <th className="px-3 py-2.5 text-left">Trigger</th>
                  <th className="px-3 py-2.5 text-left">Total Runs</th>
                  <th className="px-3 py-2.5 text-left">Success</th>
                  <th className="px-3 py-2.5 text-left">Last Run</th>
                  <th className="px-3 py-2.5 text-left">Status</th>
                  <th className="px-4 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((wf) => (
                  <WorkflowRow key={wf.id} wf={wf} />
                ))}
              </tbody>
            </table>
          </div>
        )}

        <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant/70 px-4 py-3">
          <span className="text-sm text-on-surface-variant">
            Showing {rows.length}
            {total !== null && total !== undefined && status === "all" && !query
              ? ` of ${total}`
              : ""}
          </span>

          <div className="flex items-center gap-1">
            <Button
 variant="outline"
              size="sm"
              className="size-8 p-0"
              disabled={pageIndex === 0}
              onClick={() => setPageIndex((index) => Math.max(index - 1, 0))}
              aria-label="Previous page"
            >
              <ChevronLeft />
            </Button>

            {/* Only FETCHED pages get a number: the endpoint is keyset
                -paginated, so page 9 has no address until pages 1-8 have been
                walked. A "… 9 10" jump would be a dead control. */}
            {Array.from({ length: pageCount }).map((_, index) => (
              <Button
 key={index}
                variant={index === pageIndex ? "default" : "outline"}
                size="sm"
                className="size-8 p-0 tabular-nums"
                onClick={() => setPageIndex(index)}
              >
                {index + 1}
              </Button>
            ))}

            <Button
 variant="outline"
              size="sm"
              className="size-8 p-0"
              disabled={!canGoNext || isFetchingNextPage}
              onClick={() => {
                if (pageIndex + 1 < pageCount) {
                  setPageIndex((index) => index + 1)
                  return
                }
                void fetchNextPage().then(() => setPageIndex((index) => index + 1))
              }}
              aria-label="Next page"
            >
              <ChevronRight />
            </Button>
          </div>
        </footer>
      </section>
    </div>
  )
}

function WorkflowRow({ wf }: { wf: WorkflowListItem }) {
  const actions = useWorkflowActions(wf.id, wf.name)
  const badge = statusMeta(
    WORKFLOW_BADGE_META,
    // `live_editing` is Live carrying an unpublished draft. Status answers "is
    // it running?", so it says Live; the draft is reported under the name.
    wf.badge === "live_editing" ? "live" : wf.badge,
    "draft",
  )
  const paused = wf.badge === "paused"
  const archived = wf.badge === "archived"
  const draft = wf.badge === "draft"

  return (
    <tr
      className={cn(
        "border-b border-outline-variant/50 last:border-b-0 hover:bg-surface-container/40",
        actions.busy && "pointer-events-none opacity-50",
      )}
    >
      {actions.dialog}

      <td className="px-4 py-3">
        <Link href={actions.detailHref} className="group/name flex items-center gap-2.5">
          {/* Tinted tile per row — the reference's most visible row feature.
              Hashed off the id, so a row keeps its colour when filtered. */}
          <span
            className={cn(
              "flex size-7 shrink-0 items-center justify-center rounded-md",
              rowTone(wf.id),
            )}
          >
            <Waypoints className="size-3.5" />
          </span>
          <span className="flex min-w-0 flex-col">
            <span className="truncate font-medium text-on-surface group-hover/name:underline">
              {wf.name}
            </span>
            {wf.badge === "live_editing" ? (
              <span className="flex items-center gap-1 text-xs text-amber-600 dark:text-amber-500">
                <span className="size-1.5 rounded-full bg-amber-500" />
                Unpublished changes
              </span>
            ) : null}
          </span>
        </Link>
      </td>

      <td className="px-3 py-3 capitalize text-on-surface-variant">{wf.trigger ?? "—"}</td>

      <td className="px-3 py-3 tabular-nums text-on-surface">
        {wf.runs > 0 ? wf.runs.toLocaleString() : "—"}
      </td>

      <td className="px-3 py-3">
        <SuccessCell rate={wf.success_rate} />
      </td>

      <td className="px-3 py-3 text-on-surface-variant">
        {wf.last_run_at ? (
          <span className="inline-flex items-center gap-1.5">
            <Clock3 className="size-3.5 shrink-0 opacity-70" />
            {relativeTime(wf.last_run_at)}
          </span>
        ) : (
          "Not run yet"
        )}
      </td>

      <td className="px-3 py-3">
        <span
          className={cn(
            "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium",
            badge.chip,
          )}
        >
          {badge.label}
        </span>
      </td>

      <td className="px-4 py-3">
        <div className="flex items-center justify-end gap-1">
          <TextAction label="Run" onClick={actions.runNow} disabled={draft} />
          <TextAction label="Edit" onClick={actions.edit} />
          {/* Play when paused, pause when running — one slot, as in the
              reference. A draft has nothing to pause, so it is inert with a
              reason rather than silently dead. */}
          {/* Archived rows get Restore: `resume` sets status back to active,
              which IS the un-archive — so the loop closes without a new
              endpoint. */}
          <IconAction
            icon={paused || archived ? Play : Pause}
            label={
              draft
                ? "Publish first"
                : archived
                  ? "Restore"
                  : paused
                    ? "Resume"
                    : "Pause"
            }
            onClick={paused || archived ? actions.resume : actions.pause}
            disabled={draft}
          />

          <MoreMenu
            name={wf.name}
            archived={archived}
            onArchive={() => void actions.archive(wf.name)}
          />
        </div>
      </td>
    </tr>
  )
}

/**
 * One card, carrying every column the row carries. That parity is the rule: a
 * card view that quietly drops Success is worse than no card view, because
 * nothing on screen tells you what is missing.
 */
function WorkflowCard({ wf }: { wf: WorkflowListItem }) {
  const actions = useWorkflowActions(wf.id, wf.name)
  const badge = statusMeta(
    WORKFLOW_BADGE_META,
    wf.badge === "live_editing" ? "live" : wf.badge,
    "draft",
  )
  const paused = wf.badge === "paused"
  const archived = wf.badge === "archived"
  const draft = wf.badge === "draft"

  return (
    <article
      className={cn(
        "group flex flex-col rounded-xl border bg-surface-container-lowest",
        // Same highlight as a library card: the border takes the THEME's accent
        // on hover, so the mark is the user's colour rather than ours, and
        // `focus-within` gives the keyboard the same card the mouse would get.
        "card-raised card-raised-hover border-outline-variant transition-colors duration-150",
        "hover:border-primary focus-within:border-primary",
        actions.busy && "pointer-events-none opacity-50",
      )}
    >
      {actions.dialog}

      <div className="flex items-start gap-2.5 p-3.5">
        <span
          className={cn(
            "flex size-7 shrink-0 items-center justify-center rounded-md",
            rowTone(wf.id),
          )}
        >
          <Waypoints className="size-3.5" />
        </span>
        <Link
          href={actions.detailHref}
          className="group/name flex min-w-0 flex-1 flex-col"
        >
          <span
            title={wf.name}
            className="truncate font-medium text-on-surface group-hover/name:underline"
          >
            {wf.name}
          </span>
          {/* Trigger rides under the name rather than taking a slot of its own:
              it describes WHEN this runs, which belongs with what it is. */}
          <span className="truncate text-xs capitalize text-on-surface-variant">
            {wf.trigger ?? "No trigger"}
          </span>
          {wf.badge === "live_editing" ? (
            <span className="mt-1 flex items-center gap-1 text-xs text-amber-600 dark:text-amber-500">
              <span className="size-1.5 rounded-full bg-amber-500" />
              Unpublished changes
            </span>
          ) : null}
        </Link>
        <span
          className={cn(
            "inline-flex shrink-0 items-center rounded-md border px-2 py-0.5 text-xs font-medium",
            badge.chip,
          )}
        >
          {badge.label}
        </span>
      </div>

      <dl className="grid grid-cols-3 gap-2 border-t border-outline-variant/60 px-3.5 py-3 text-sm">
        <div className="flex min-w-0 flex-col gap-0.5">
          <dt className="ui-label">Runs</dt>
          <dd className="tabular-nums text-on-surface">
            {wf.runs > 0 ? wf.runs.toLocaleString() : "\u2014"}
          </dd>
        </div>
        <div className="flex min-w-0 flex-col gap-0.5">
          <dt className="ui-label">Success</dt>
          <dd>
            <SuccessCell rate={wf.success_rate} />
          </dd>
        </div>
        <div className="flex min-w-0 flex-col gap-0.5">
          <dt className="ui-label">Last run</dt>
          <dd className="truncate text-on-surface-variant" title={
            wf.last_run_at ? relativeTime(wf.last_run_at) : "Not run yet"
          }>
            {wf.last_run_at ? relativeTime(wf.last_run_at) : "Not run yet"}
          </dd>
        </div>
      </dl>

      <div className="flex items-center gap-1 border-t border-outline-variant/60 px-2.5 py-2">
        <TextAction label="Run" onClick={actions.runNow} disabled={draft} />
        <TextAction label="Edit" onClick={actions.edit} />
        <div className="ml-auto flex items-center gap-1">
          <IconAction
            icon={paused || archived ? Play : Pause}
            label={
              draft ? "Publish first" : archived ? "Restore" : paused ? "Resume" : "Pause"
            }
            onClick={paused || archived ? actions.resume : actions.pause}
            disabled={draft}
          />
          <MoreMenu
            name={wf.name}
            archived={archived}
            onArchive={() => void actions.archive(wf.name)}
          />
        </div>
      </div>
    </article>
  )
}

/** Shared by the row and the card, so a menu item added to one cannot go
 *  missing from the other. ARCHIVE only: destructive actions stay behind the
 *  menu, never one slot from Edit. */
function MoreMenu({
  name,
  archived,
  onArchive,
}: {
  name: string
  archived: boolean
  onArchive: () => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="size-8 text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
          aria-label={`More actions for ${name}`}
        >
          <MoreHorizontal />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        {!archived ? (
          <DropdownMenuItem
            variant="destructive"
            onSelect={(event) => {
              event.preventDefault()
              onArchive()
            }}
          >
            Archive
          </DropdownMenuItem>
        ) : null}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/** null = nothing has finished yet, which is NOT 0% — colouring that red would
 *  accuse a brand-new workflow of failing. */
function SuccessCell({ rate }: { rate: number | null }) {
  if (rate === null) return <span className="text-on-surface-variant">—</span>
  return (
    <span
      className={cn(
        "font-medium tabular-nums",
        rate < 70
          ? "text-rose-600 dark:text-rose-400"
          : rate < 90
            ? "text-amber-600 dark:text-amber-500"
            : "text-emerald-600 dark:text-emerald-400",
      )}
    >
      {rate}%
    </span>
  )
}

/** Text action — borderless, box on hover. A label needs no tooltip to be
 *  understood, which is the point of spending the width on words. */
function TextAction({
  label,
  onClick,
  href,
  disabled,
}: {
  label: string
  onClick?: () => void
  href?: string
  disabled?: boolean
}) {
  const className = cn(
    "rounded-md px-2 py-1 text-sm transition-colors",
    disabled
      ? "cursor-not-allowed text-on-surface-variant/40"
      : "text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface",
  )
  if (href && !disabled) {
    return (
      <Link href={href} className={className}>
        {label}
      </Link>
    )
  }
  const button = (
    <button type="button" onClick={onClick} disabled={disabled} className={className}>
      {label}
    </button>
  )
  if (!disabled) return button
  return (
    <Tooltip>
      {/* A disabled button fires no events, so the tooltip needs a live
          wrapper — and a greyed word with no reason is the worst dead control. */}
      <TooltipTrigger asChild>
        <span className="inline-flex">{button}</span>
      </TooltipTrigger>
      <TooltipContent>Publish this workflow first</TooltipContent>
    </Tooltip>
  )
}

function IconAction({
  icon: Icon,
  label,
  onClick,
  disabled,
}: {
  icon: typeof Pause
  label: string
  onClick?: () => void
  disabled?: boolean
}) {
  const button = (
    <Button
 variant="ghost"
      size="icon"
      disabled={disabled}
      onClick={onClick}
      aria-label={label}
      className="size-8 text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface">
      <Icon />
    </Button>
  )
  return (
    <Tooltip>
      {/* A disabled button fires no events, so the trigger needs a live
          wrapper or the tooltip never opens. */}
      <TooltipTrigger asChild>
        {disabled ? <span className="inline-flex">{button}</span> : button}
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  )
}

/** Client-side CSV of the CURRENT view. No export endpoint exists, and none is
 *  needed: the rows are already in memory. */
function exportCsv(rows: WorkflowListItem[]): void {
  downloadCsv({
    filename: "workflows.csv",
    header: ["Name", "Status", "Trigger", "Runs", "Success %", "Last run", "Uses"],
    rows: rows.map((wf) => [
      wf.name,
      wf.badge,
      wf.trigger ?? "",
      String(wf.runs),
      wf.success_rate === null ? "" : String(wf.success_rate),
      wf.last_run_at ? new Date(wf.last_run_at).toLocaleString() : "",
      wf.providers.join(" "),
    ]),
  })
}
