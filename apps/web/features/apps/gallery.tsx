"use client"

/**
 * /apps — every app this account has, in one table.
 *
 * It used to be three tabs: custom, installed, and the marketplace. The
 * first two are the same question with different answers ("where did this come
 * from?"), and the third was a shop filed inside a filing cabinet. So: ONE
 * list, provenance demoted to a filter, and the marketplace behind its own
 * button where cards have the room to sell something.
 *
 * Deliberately the SAME table as the workflows page — same panel, same in-panel
 * toolbar, same header row, same tinted row tile, same right-aligned text
 * actions. Two management surfaces that look like two products is a tax the
 * reader pays on every visit; only the columns and the words differ here.
 */

import { useMemo, useState } from "react"
import Link from "next/link"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import {
  Blocks,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Clock3,
  Download,
  History,
  MoreHorizontal,
  Pin,
  PinOff,
  Search,
  Store,
  Trash2,
  TriangleAlert,
} from "lucide-react"
import { toast } from "sonner"

import { AppGlyph } from "@/components/ui/app-glyph"
import { SearchField } from "@/components/ui/search-field"
import { ViewToggle, useViewMode } from "@/components/ui/view-toggle"
import { Button } from "@/components/ui/button"
import { PageHeading } from "@/components/ui/page-heading"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { CreateAppButton } from "@/features/apps/create-app-button"
import { archiveApp, pinApp, type AppListItem } from "@/lib/api/apps"
import { useApps, useMe } from "@/lib/hooks/queries"
import { appUrl } from "@/lib/app-urls"
import { downloadCsv } from "@/lib/csv"
import { useConfirm } from "@/lib/hooks/use-confirm"
import { relativeTime } from "@/lib/format"
import { cn } from "@/lib/utils"

/** Where it came from — durable, so a filter rather than a place to keep it. */
type Origin = "all" | "custom" | "installed"
/** What state it is in — empties out as you fix things, which is what a filter
 *  should do and what a tab should never do. */
type State = "all" | "live" | "draft" | "needs_setup"
type Sort = "updated" | "name" | "parts"

const ORIGINS: { key: Origin; label: string }[] = [
  { key: "all", label: "All Apps" },
  { key: "custom", label: "Custom" },
  { key: "installed", label: "Installed" },
]

const STATES: { key: State; label: string }[] = [
  { key: "all", label: "Any Status" },
  { key: "live", label: "Live" },
  { key: "needs_setup", label: "Needs setup" },
  { key: "draft", label: "Draft" },
]

/** Rows per page — the workflows table's own server page size, so the two
 *  tables scroll the same amount before they ask for more. */
const PAGE_SIZE = 10

const SORTS: { key: Sort; label: string }[] = [
  { key: "updated", label: "Last Updated" },
  { key: "name", label: "Name" },
  { key: "parts", label: "Most sections" },
]

export function AppsGallery() {
  const queryClient = useQueryClient()
  const { confirm, dialog } = useConfirm()
  const [query, setQuery] = useState("")
  const [origin, setOrigin] = useState<Origin>("all")
  const [view, setView] = useViewMode("apps")
  const [state, setState] = useState<State>("all")
  const [sort, setSort] = useState<Sort>("updated")
  const [pageIndex, setPageIndex] = useState(0)

  const { data, isLoading, isError } = useApps()
  const me = useMe()
  const apps = useMemo(() => data ?? [], [data])

  const pin = useMutation({
    mutationFn: (app: AppListItem) => pinApp(app.id, !app.pinned),
    onSuccess: (_data, app) => {
      // The sidebar reads the same query, so it updates with the row.
      void queryClient.invalidateQueries({ queryKey: ["apps"] })
      toast.success(
        app.pinned ? `${app.name} removed from the sidebar` : `${app.name} pinned to the sidebar`,
      )
    },
    onError: (error: Error) => toast.error(error.message || "Couldn't pin that app"),
  })

  const remove = useMutation({
    mutationFn: (app: AppListItem) => archiveApp(app.id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["apps"] }),
    onError: (error: Error) => toast.error(error.message || "Couldn't remove that app"),
  })

  /** Everything a single app needs, in one place: the archive/delete wording
   *  is written ONCE and both the row and the card get the same dialog. */
  const itemProps = (app: AppListItem) => ({
    app,
    meId: me.data?.id,
    busy: remove.isPending || pin.isPending,
    onPin: () => pin.mutate(app),
    onRemove: async () => {
      const isDraft = app.status === "draft"
      const ok = await confirm({
        title: isDraft ? `Delete ${app.name}?` : `Archive ${app.name}?`,
        description: isDraft
          ? "It was never switched on, so this removes it and the workflow copies it made — they exist only for this build."
          : "It stops appearing in your apps. Its workflows, and everything they have run, are kept.",
        confirmLabel: isDraft ? "Delete draft" : "Archive",
        destructive: true,
      })
      if (ok) remove.mutate(app)
    },
  })

  const rows = useMemo(() => {
    const needle = query.trim().toLowerCase()
    const filtered = apps.filter((app) => {
      if (origin === "custom" && app.is_installed) return false
      if (origin === "installed" && !app.is_installed) return false
      if (state === "draft" && app.status !== "draft") return false
      if (state === "live" && (app.status !== "active" || app.has_dormant_section)) return false
      if (state === "needs_setup" && !app.has_dormant_section) return false
      return (
        needle === "" ||
        app.name.toLowerCase().includes(needle) ||
        (app.description ?? "").toLowerCase().includes(needle) ||
        app.sections.some((section) => section.name.toLowerCase().includes(needle))
      )
    })
    const sorted = [...filtered]
    if (sort === "name") sorted.sort((a, b) => a.name.localeCompare(b.name))
    else if (sort === "parts") sorted.sort((a, b) => b.section_count - a.section_count)
    else sorted.sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""))
    return sorted
  }, [apps, query, origin, state, sort])

  /**
   * Paged in the browser, unlike the workflows table.
   *
   * `GET /apps` returns the account's apps in one response — there is no cursor
   * to walk — so every page number here addresses rows that are already loaded.
   * That makes the controls honest: nothing is a dead jump, which is exactly
   * why the workflows table only numbers the pages it has fetched.
   */
  const pageCount = Math.max(1, Math.ceil(rows.length / PAGE_SIZE))
  const page = Math.min(pageIndex, pageCount - 1)
  const visible = rows.slice(page * PAGE_SIZE, page * PAGE_SIZE + PAGE_SIZE)

  const drafts = apps.filter((app) => app.status === "draft").length
  const broken = apps.filter((app) => app.has_dormant_section).length

  return (
    <div className="flex w-full flex-col gap-6 px-6 py-8 md:px-10">
      {dialog}

      <PageHeading
        title="Apps"
        description={
          <>
            What your team opens to get things done
            {drafts > 0 || broken > 0 ? " — " : "."}
            {broken > 0 ? `${broken} need${broken === 1 ? "s" : ""} setup` : ""}
            {broken > 0 && drafts > 0 ? ", " : ""}
            {drafts > 0 ? `${drafts} still being built` : ""}
            {drafts > 0 || broken > 0 ? "." : ""}
          </>
        }
        action={
          <div className="flex items-center gap-2">
            {/* The date chip the workflows header carries earns its place beside
                run history; beside a list of apps it says nothing, so the slot
                goes to the shop. */}
            <Button asChild variant="outline">
              <Link href="/library/apps">
                <Store />
                Browse marketplace
              </Link>
            </Button>
            <CreateAppButton label="Create App"/>
          </div>
        }
      />

      <section className="card-raised overflow-hidden rounded-xl border border-outline-variant bg-card">
        {/* Toolbar INSIDE the panel: the filters belong to the table they
            shape, exactly as on the workflows page. */}
        <div className="flex items-center gap-2 overflow-x-auto px-3 py-3">
          <SearchField
            value={query}
            onChange={(next) => {
              setQuery(next)
              setPageIndex(0)
            }}
            placeholder="Search Apps…"
            className="min-w-40 flex-1 lg:max-w-72"
          />

          {/* Every filter resets to page one: page 3 of the old result set is
              a different set of rows, and staying on it lands you nowhere. */}
          <FilterMenu
            options={ORIGINS}
            value={origin}
            onChange={(next) => {
              setOrigin(next)
              setPageIndex(0)
            }}
          />
          <FilterMenu
            options={STATES}
            value={state}
            onChange={(next) => {
              setState(next)
              setPageIndex(0)
            }}
          />
          <FilterMenu
            options={SORTS}
            value={sort}
            onChange={(next) => {
              setSort(next)
              setPageIndex(0)
            }}
          />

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

        {isError ? (
          <p className="border-t border-outline-variant/70 px-4 py-10 text-center text-sm text-destructive">
            Couldn&apos;t load your apps.
          </p>
        ) : isLoading ? (
          <div className="border-t border-outline-variant/70">
            {Array.from({ length: 3 }).map((_, index) => (
              <div
                key={index}
                className="h-16 animate-pulse border-b border-outline-variant/50 bg-surface-container/40 last:border-b-0"
              />
            ))}
          </div>
        ) : apps.length === 0 ? (
          <EmptyApps />
        ) : rows.length === 0 ? (
          <p className="border-t border-outline-variant/70 px-4 py-10 text-center text-sm text-on-surface-variant">
            No apps match this filter or search.
          </p>
        ) : view === "cards" ? (
          <div className="grid gap-3 border-t border-outline-variant/70 p-3 sm:grid-cols-2 xl:grid-cols-3">
            {visible.map((app) => (
              <AppCard key={app.id} {...itemProps(app)} />
            ))}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full table-fixed text-sm">
              <thead>
                <tr className="ui-label border-y border-outline-variant/70 bg-surface-container/50">
                  <th className="w-[26%] px-4 py-2.5 text-left">App Name</th>
                  <th className="w-[10%] px-3 py-2.5 text-left">Sections</th>
                  <th className="w-[16%] px-3 py-2.5 text-left">Health</th>
                  <th className="w-[7%] px-3 py-2.5 text-left">Version</th>
                  <th className="w-[14%] px-3 py-2.5 text-left">Updated</th>
                  <th className="w-[9%] px-3 py-2.5 text-left">Status</th>
                  <th className="w-[18%] px-4 py-2.5 text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((app) => (
                  <AppTableRow key={app.id} {...itemProps(app)} />
                ))}
              </tbody>
            </table>
          </div>
        )}

        {rows.length > 0 ? (
          <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-outline-variant/70 px-4 py-3">
            <span className="text-sm text-on-surface-variant">
              Showing {visible.length}
              {rows.length !== visible.length ? ` of ${rows.length}` : ""}
              {rows.length === 1 ? " app" : " apps"}
            </span>

            <div className="flex items-center gap-1">
              <Button
 variant="outline"
                size="sm"
                className="size-8 p-0"
                disabled={page === 0}
                onClick={() => setPageIndex((index) => Math.max(index - 1, 0))}
                aria-label="Previous page"
              >
                <ChevronLeft />
              </Button>

              {Array.from({ length: pageCount }).map((_, index) => (
                <Button
 key={index}
                  variant={index === page ? "default" : "outline"}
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
                disabled={page>= pageCount - 1}
                onClick={() => setPageIndex((index) => Math.min(index + 1, pageCount - 1))}
                aria-label="Next page"
              >
                <ChevronRight />
              </Button>
            </div>
          </footer>
        ) : null}
      </section>
    </div>
  )
}

function AppTableRow({
  app,
  meId,
  busy,
  onPin,
  onRemove,
}: {
  app: AppListItem
  meId?: string
  busy: boolean
  onPin: () => void
  onRemove: () => void
}) {
  const isDraft = app.status === "draft"
  const needsSetup = app.sections.filter((section) => !section.is_live).length
  const live = !isDraft && needsSetup === 0
  // A draft's own page, not the create wizard: the wizard reads a LOCAL draft
  // and showed "no parts yet" over an app that already had two built pieces.
  const resumeHref = `/apps/${app.id}/setup`
  const progress = isDraft ? draftProgress(app) : null
  const actor = app.updated_by ? (app.updated_by === meId ? "you" : "a teammate") : null

  return (
    <tr
      className={cn(
        "border-b border-outline-variant/50 last:border-b-0 hover:bg-surface-container/40",
        busy && "pointer-events-none opacity-50",
      )}
    >
      <td className="px-4 py-3 align-middle">
        <Link
          href={isDraft ? resumeHref : `/apps/${app.id}/setup`}
          className="group/name flex items-center gap-2.5"
        >
          {/* The app's OWN tile: the glyph it was given, on the colour it was
              given. A workflow row hashes a tone from its id because it has no
              identity of its own to show; an app chose both, and rendering
              initials on a random tone threw away the choice. */}
          <AppGlyph app={app} size="sm" className="size-7 rounded-md" />
          <span className="flex min-w-0 flex-col">
            {/* `truncate` on a `table-fixed` column: a long name ends in an
                ellipsis instead of stretching the table and pushing the
                actions off screen. The full name is the title attribute. */}
            <span
              title={app.name}
              className="truncate font-medium text-on-surface group-hover/name:underline"
            >
              {app.name}
            </span>
            <span className="truncate text-xs text-on-surface-variant">
              {isDraft
                ? "Unfinished"
                : app.is_installed
                  ? "From marketplace"
                  : app.is_published
                    ? "Published"
                    : "Custom app"}
            </span>
          </span>
        </Link>
      </td>

      <td className="px-3 py-3 align-middle text-on-surface-variant">
        {app.section_count} {app.section_count === 1 ? "section" : "sections"}
      </td>

      <td className="px-3 py-3 align-middle">
        <Health progress={progress} needsSetup={needsSetup} barClassName="max-w-24" />
      </td>

      <td className="px-3 py-3 align-middle tabular-nums text-on-surface">v{app.version}</td>

      <td className="px-3 py-3 align-middle text-on-surface-variant">
        {/* Both lines always render — an author on one row and none on the
            next made neighbouring rows different heights. */}
        <span className="flex min-w-0 flex-col">
          <span className="inline-flex items-center gap-1.5">
            <Clock3 className="size-3.5 shrink-0 opacity-70" />
            {app.updated_at ? relativeTime(app.updated_at) : "—"}
          </span>
          <span className="truncate text-xs">{actor ? `by ${actor}` : "\u00a0"}</span>
        </span>
      </td>

      <td className="px-3 py-3 align-middle">
        <StatusChip isDraft={isDraft} live={live} />
      </td>

      <td className="px-4 py-3 align-middle">
        <div className="flex items-center justify-end gap-1">
          {/* Only a live app can be pinned: the nav entry opens the running
              surface, and a draft has none. Shown filled when pinned so the
              state is the icon rather than a tooltip. */}
          {live ? (
            <Button
 variant="ghost"
              size="icon"
              className={cn(
                "size-8",
                app.pinned
                  ? "text-primary hover:text-primary"
                  : "text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface",
              )}
              onClick={onPin}
              disabled={busy}
              title={app.pinned ? "Remove from sidebar" : "Pin to sidebar"}>
              {app.pinned ? <PinOff /> : <Pin />}
              <span className="sr-only">
                {app.pinned ? `Unpin ${app.name}` : `Pin ${app.name} to the sidebar`}
              </span>
            </Button>
          ) : null}

          {isDraft ? (
            // One wide slot instead of two narrow ones: the pair of columns is
            // the same total width, so the ⋯ stays put down the whole table.
            <TextAction label="Finish setup" href={resumeHref} className="w-[7.5rem]" />
          ) : (
            <>
              {/* Edit opens the EDITOR — the same five steps the app's own page
                  sends you to. It used to point at `/setup`, the read-only page,
                  which meant two things: the label lied, and for an app that was
                  not live "Edit" and "Fix" beside it were the identical link. */}
              <TextAction label="Edit" href={resumeHref} className="w-[3.5rem]" />
              <TextAction
                label={live ? "Open" : "Fix"}
                href={live ? appUrl(app.slug) : `/apps/${app.id}/setup`}
                className="w-[3.5rem]"
              />
            </>
          )}

          {/* "Publish to marketplace" is deliberately absent for now, with the
              app page's control: offering to list an app before the install
              side is ready promises something we cannot keep. The dialog, its
              API and the `?list=1` deep link all remain. */}
          <AppMoreMenu app={app} isDraft={isDraft} onRemove={onRemove} />
        </div>
      </td>
    </tr>
  )
}

/** Health, shared by the row and the card: a draft shows how far its build got,
 *  a live app shows whether every part is running. */
function Health({
  progress,
  needsSetup,
  barClassName,
}: {
  progress: { label: string; done: number; total: number } | null
  needsSetup: number
  barClassName?: string
}) {
  if (progress) {
    return (
      <span className="flex flex-col gap-1">
        <span
          className={cn(
            "flex h-1 w-full overflow-hidden rounded-full bg-outline-variant",
            barClassName,
          )}
        >
          <span
            className="bg-primary"
            style={{ width: `${Math.round((progress.done / progress.total) * 100)}%` }}
          />
        </span>
        <span className="truncate text-xs text-on-surface-variant">
          {progress.label} · {progress.done} of {progress.total}
        </span>
      </span>
    )
  }
  if (needsSetup > 0) {
    return (
      <span className="inline-flex items-center gap-1.5 text-amber-600 dark:text-amber-500">
        <TriangleAlert className="size-3.5 shrink-0" />
        {needsSetup} needs setup
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1.5 text-emerald-600 dark:text-emerald-400">
      <CheckCircle2 className="size-3.5 shrink-0" />
      All set
    </span>
  )
}

/** The status chip, shared so Draft / Live / Setup cannot say one thing in the
 *  table and another on a card. */
function StatusChip({ isDraft, live }: { isDraft: boolean; live: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center rounded-md border px-2 py-0.5 text-xs font-medium",
        isDraft
          ? "border-border bg-muted text-muted-foreground"
          : live
            ? "border-green-200 bg-green-50 text-green-700"
            : "border-amber-200 bg-amber-50 text-amber-700",
      )}
    >
      {isDraft ? "Draft" : live ? "Live" : "Setup"}
    </span>
  )
}

/** Shared overflow menu — an item added here reaches both views. */
function AppMoreMenu({
  app,
  isDraft,
  onRemove,
}: {
  app: AppListItem
  isDraft: boolean
  onRemove: () => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          size="icon"
          className="size-8 text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface"
        >
          <MoreHorizontal />
          <span className="sr-only">More for {app.name}</span>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end">
        <DropdownMenuItem asChild>
          <Link href={`/apps/${app.id}/versions`}>
            <History className="size-3.5" />
            Version history
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem variant="destructive" onSelect={onRemove}>
          <Trash2 className="size-3.5" />
          {isDraft ? "Delete draft" : "Archive"}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

/**
 * One app as a card, carrying every column the row carries plus the one thing
 * the table had no room for: the app's own description.
 */
function AppCard({
  app,
  meId,
  busy,
  onPin,
  onRemove,
}: {
  app: AppListItem
  meId?: string
  busy: boolean
  onPin: () => void
  onRemove: () => void
}) {
  const isDraft = app.status === "draft"
  const needsSetup = app.sections.filter((section) => !section.is_live).length
  const live = !isDraft && needsSetup === 0
  const resumeHref = `/apps/${app.id}/setup`
  const progress = isDraft ? draftProgress(app) : null
  const actor = app.updated_by ? (app.updated_by === meId ? "you" : "a teammate") : null

  return (
    <article
      className={cn(
        "group flex flex-col rounded-xl border bg-surface-container-lowest",
        // Same highlight as a library card: the border takes the THEME's accent
        // on hover, so the mark is the user's colour rather than ours, and
        // `focus-within` gives the keyboard the same card the mouse would get.
        "card-raised card-raised-hover border-outline-variant transition-colors duration-150",
        "hover:border-primary focus-within:border-primary",
        busy && "pointer-events-none opacity-50",
      )}
    >
      <div className="flex items-start gap-2.5 p-3.5">
        <AppGlyph app={app} size="sm" className="size-9 rounded-lg" />
        <Link
          href={isDraft ? resumeHref : `/apps/${app.id}/setup`}
          className="group/name flex min-w-0 flex-1 flex-col"
        >
          <span
            title={app.name}
            className="truncate font-medium text-on-surface group-hover/name:underline"
          >
            {app.name}
          </span>
          <span className="truncate text-xs text-on-surface-variant">
            {isDraft
              ? "Unfinished"
              : app.is_installed
                ? "From marketplace"
                : app.is_published
                  ? "Published"
                  : "Custom app"}
          </span>
        </Link>
        <StatusChip isDraft={isDraft} live={live} />
      </div>

      {/* Two lines always reserved, whether or not there IS a description: a
          card with one and its neighbour with none made the grid ragged. */}
      <p className="line-clamp-2 min-h-8 px-3.5 text-xs text-on-surface-variant">
        {app.description ?? "\u00a0"}
      </p>

      <div className="mt-3 flex flex-col gap-2 border-t border-outline-variant/60 px-3.5 py-3 text-sm">
        <div className="flex items-center justify-between gap-2">
          <span className="text-on-surface-variant">
            {app.section_count} {app.section_count === 1 ? "section" : "sections"}
          </span>
          <span className="tabular-nums text-on-surface">v{app.version}</span>
        </div>
        <Health progress={progress} needsSetup={needsSetup} />
        <span className="inline-flex items-center gap-1.5 text-xs text-on-surface-variant">
          <Clock3 className="size-3.5 shrink-0 opacity-70" />
          {app.updated_at ? relativeTime(app.updated_at) : "\u2014"}
          {actor ? ` by ${actor}` : ""}
        </span>
      </div>

      <div className="flex items-center gap-1 border-t border-outline-variant/60 px-2.5 py-2">
        {live ? (
          <Button
            variant="ghost"
            size="icon"
            className={cn(
              "size-8",
              app.pinned
                ? "text-primary hover:text-primary"
                : "text-on-surface-variant hover:bg-surface-container-high hover:text-on-surface",
            )}
            onClick={onPin}
            disabled={busy}
            title={app.pinned ? "Remove from sidebar" : "Pin to sidebar"}
          >
            {app.pinned ? <PinOff /> : <Pin />}
            <span className="sr-only">
              {app.pinned ? `Unpin ${app.name}` : `Pin ${app.name} to the sidebar`}
            </span>
          </Button>
        ) : null}

        <div className="ml-auto flex items-center gap-1">
          {isDraft ? (
            <TextAction label="Finish setup" href={resumeHref} />
          ) : (
            <>
              <TextAction label="Edit" href={resumeHref} />
              <TextAction
                label={live ? "Open" : "Fix"}
                href={live ? appUrl(app.slug) : `/apps/${app.id}/setup`}
              />
            </>
          )}
          <AppMoreMenu app={app} isDraft={isDraft} onRemove={onRemove} />
        </div>
      </div>
    </article>
  )
}

/** What is on screen, as a file. The columns are the table's own — an export
 *  that does not match what you were looking at is a different report. */
function exportCsv(rows: AppListItem[]): void {
  downloadCsv({
    filename: "apps.csv",
    header: ["Name", "Status", "Sections", "Needs setup", "Version", "Updated", "Origin"],
    rows: rows.map((app) => [
      app.name,
      app.status,
      String(app.section_count),
      String(app.sections.filter((section) => !section.is_live).length),
      String(app.version),
      app.updated_at ? new Date(app.updated_at).toLocaleString() : "",
      app.is_installed ? "installed" : app.is_published ? "published" : "custom",
    ]),
  })
}

/**
 * How far a draft got — DERIVED from what it holds, never stored.
 *
 * The same rule the wizard uses to decide where to drop you back in, so the row
 * and the wizard can never disagree. A stored step number would go stale the
 * moment anything else touched the app.
 */
function draftProgress(app: AppListItem): { label: string; done: number; total: number } {
  if (app.section_count === 0) return { label: "Choose sections", done: 1, total: 5 }
  if (app.sections.some((section) => !section.is_live)) {
    return { label: "Finish setup", done: 3, total: 5 }
  }
  return { label: "Almost there", done: 4, total: 5 }
}

function FilterMenu<T extends string>({
  options,
  value,
  onChange,
}: {
  options: { key: T; label: string }[]
  value: T
  onChange: (next: T) => void
}) {
  const label = options.find((option) => option.key === value)?.label ?? options[0].label
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" className="shrink-0">
          {label}
          <ChevronDown className="opacity-60" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start">
        {options.map((option) => (
          <DropdownMenuCheckboxItem
            key={option.key}
            checked={value === option.key}
            onCheckedChange={() => onChange(option.key)}
          >
            {option.label}
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

function TextAction({
  label,
  href,
  onClick,
  className: extra,
}: {
  label: string
  href?: string
  onClick?: () => void
  /** A fixed width, so the same action sits in the same place on every row. */
  className?: string
}) {
  const className = cn(
    "rounded-md px-2 py-1 text-center text-sm text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface",
    extra,
  )
  if (href) {
    return (
      <Link href={href} className={className}>
        {label}
      </Link>
    )
  }
  return (
    <button type="button" onClick={onClick} className={className}>
      {label}
    </button>
  )
}

/** "2d ago" — coarse on purpose: an exact timestamp in a list is noise, and the
 *  app's own page has the real one. */
function EmptyApps() {
  return (
    <div className="flex flex-col items-center gap-3 border-t border-outline-variant/70 px-6 py-16 text-center">
      <span className="flex size-10 items-center justify-center rounded-lg bg-surface-container">
        <Blocks className="size-5 text-on-surface-variant" />
      </span>
      <p className="text-sm font-medium text-on-surface">No apps yet</p>
      <p className="max-w-sm text-body-sm text-on-surface-variant">
        An app is a place your team opens to get one job done. Build one from your workflows,
        or install one somebody already published.
      </p>
      <div className="mt-1 flex flex-wrap items-center justify-center gap-2">
        <Button asChild variant="outline">
          <Link href="/library/apps">
            <Store />
            Browse marketplace
          </Link>
        </Button>
        <CreateAppButton label="Create App"/>
      </div>
    </div>
  )
}
