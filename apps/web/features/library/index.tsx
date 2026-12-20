"use client"

import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useMemo } from "react"
import { useQuery } from "@tanstack/react-query"
import { Blocks, Bot, Plus, Search, Waypoints, X } from "lucide-react"

import { Button } from "@/components/ui/button"
import { SearchField } from "@/components/ui/search-field"
import { PageHeading } from "@/components/ui/page-heading"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { listGallery } from "@/lib/api/apps"
import { useGallery, useTemplates } from "@/lib/hooks/queries"
import { listTemplates } from "@/lib/api/templates"
import { CATEGORY_CHIP } from "@/lib/app-categories"
import { cn } from "@/lib/utils"

/**
 * The Library — everything you can start from, in one place.
 *
 * Three kinds, three tabs, and each tab is a REAL URL (`/library/workflows`,
 * `/library/agents`, `/library/apps`). Tab state in React would have made every
 * one of them unlinkable and broken the back button; as routes they can be sent
 * to someone, bookmarked, and each keeps its own filters in its own query
 * string without the three fighting over one.
 *
 * The kinds are deliberately NOT merged into one grid. A workflow is a single
 * automation you instantiate; an app is a product surface you install; an agent
 * decides rather than follows. One card shape would have to describe all three,
 * and the action differs for each ("Use" vs "Install"). Same shelf, separate
 * shelves.
 *
 * Order is workflows first: it is what exists in quantity, and what someone
 * arriving with "I want to automate X" is looking for.
 */

export type LibraryTab = "workflows" | "agents" | "apps"

const TABS: Array<{
  key: LibraryTab
  label: string
  href: string
  icon: typeof Waypoints
  /** What this kind IS. The heading says where you are; this says what that
   *  means, which is the part nobody could work out from three nouns. */
  blurb: string
}> = [
  {
    key: "workflows",
    label: "Workflows",
    href: "/library/workflows",
    icon: Waypoints,
    blurb: "One automation, end to end — a trigger and the steps that follow.",
  },
  {
    key: "agents",
    label: "Agents",
    href: "/library/agents",
    icon: Bot,
    blurb: "Decides what to do rather than following fixed steps. Not here yet.",
  },
  {
    key: "apps",
    label: "Apps",
    href: "/library/apps",
    icon: Blocks,
    blurb: "A finished screen your team opens. Installing gives you your own copy.",
  },
]

export function Library({
  tab,
  children,
  /** What the search box searches, in this tab's words. */
  searchPlaceholder,
  /** This shelf's categories as `[name, count]`, biggest first. Rendered by the
   *  toolbar rather than by the shelf, so every shelf gets the same chips in the
   *  same place instead of each styling its own. */
  categories = [],
  action,
}: {
  tab: LibraryTab
  children: React.ReactNode
  searchPlaceholder: string
  categories?: Array<[string, number]>
  action?: React.ReactNode
}) {
  /**
   * Counts on the tabs, because the three shelves are wildly unequal — a
   * handful of apps, dozens of workflows, no agents at all. A tab that opens
   * onto nothing is worse than one that says so before you click.
   *
   * Same query key as the category chips below, so React Query serves both from
   * ONE request — the comment above used to promise that while asking for a
   * different page size, which made it two requests that could disagree.
   */
  const templates = useTemplates({ limit: 200 })
  const gallery = useGallery()
  const current = TABS.find((entry) => entry.key === tab) ?? TABS[0]
  const counts: Record<LibraryTab, number | undefined> = {
    // The server's `total`, not the length of the page we happened to fetch.
    // `items.length` against the page size reads right only while the catalogue
    // is smaller than the limit, and goes quietly wrong the day it is not.
    workflows: templates.data?.total ?? undefined,
    agents: 0,
    apps: gallery.data?.length,
  }

  return (
    <div className="flex w-full flex-col gap-4 px-6 py-8 md:px-10">
      <PageHeading
        icon={current.icon}
        title={current.label}
        description={current.blurb}
        action={action}
      />

      {/* The switch on the left, the search on the right, one row: one changes
          WHICH results, the other narrows them, and they are the same act of
          "get me to the thing I want". */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          role="tablist"
          aria-label="Library"
          // 36px outer, matching the search field beside it — the two controls
          // in a toolbar row have to share an outer height or the row reads as
          // broken. 28px segments + 4px padding gets there while keeping the 4px
          // clearance that stops the filled pill looking welded to the outline;
          // 32px segments would have forced that clearance back down to 2px.
          // Radii are concentric: 8px outer − 4px padding = 4px inner.
          className="flex h-9 w-fit items-center gap-0.5 rounded-lg border border-outline-variant p-1"
        >
          {TABS.map((entry) => {
            const active = entry.key === tab
            const count = counts[entry.key]
            return (
              <Link
                key={entry.key}
                href={entry.href}
                role="tab"
                aria-selected={active}
                className={cn(
                  "flex h-7 items-center gap-2 rounded px-2.5 text-sm transition-colors",
                  // Filled with the accent, not a grey wash: the active segment
                  // has to be unmistakable at a glance, and the two beside it
                  // have to look like somewhere you can go.
                  active
                    ? "bg-primary font-medium text-primary-foreground"
                    : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface",
                )}
              >
                <entry.icon className="size-4" />
                {entry.label}
                {/* The count rides on the tab so an empty shelf says so before
                    you click it — "Agents 0" is information, not an error. */}
                {typeof count === "number" ? (
                  <span
                    className={cn(
                      "text-[11px] tabular-nums",
                      active ? "text-primary-foreground/70" : "text-on-surface-variant/70",
                    )}
                  >
                    {count}
                  </span>
                ) : null}
              </Link>
            )
          })}
        </div>

        <LibrarySearch placeholder={searchPlaceholder} />
      </div>

      <LibraryChips categories={categories} />

      {/* One hairline, under both control rows rather than between them: the
          switch and the filters are one act, and the line's whole job is to say
          "controls above, results below". */}
      <div className="border-t border-outline-variant" />

      {children}
    </div>
  )
}

/** Writes a filter into the URL. `replace`, not `push`: typing must not fill the
 *  back button with one entry per keystroke. */
function useUrlFilter() {
  const router = useRouter()
  const searchParams = useSearchParams()
  return {
    get: (key: string, fallback = "") => searchParams.get(key) ?? fallback,
    set: (key: string, value: string) => {
      const params = new URLSearchParams(searchParams.toString())
      if (value && value !== "all") params.set(key, value)
      else params.delete(key)
      router.replace(`?${params.toString()}`, { scroll: false })
    },
  }
}

/**
 * Search, on the right of the switch.
 *
 * It used to live in the global top bar, which grew a "Search templates…" box
 * when the pathname was exactly `/templates` — a control in the app-wide header
 * that changed shape for one route, and that would have silently stopped
 * existing the moment that route moved. A page's search belongs to the page.
 *
 * The query still travels as `?q=`, which is what the grids already read.
 */
function LibrarySearch({ placeholder }: { placeholder: string }) {
  const filter = useUrlFilter()
  const query = filter.get("q")
  return (
    <SearchField
      value={query}
      onChange={(next) => filter.set("q", next)}
      placeholder={placeholder}
      className="min-w-48 sm:w-72"
      // 36px, so it lines up with the section switch on its left.
      inputClassName="h-9"
    />
  )
}

/**
 * The filters, on their own row under the switch and the search.
 *
 * ONE implementation for every shelf, driven by the URL, so two shelves cannot
 * render two different chip styles — which is exactly what happened before, when
 * the templates page had rounded pills mapped through display labels and the
 * apps shelf had square ones on raw categories.
 *
 * Pills — a filter you toggle reads differently from the square status badges
 * on the table, which you cannot click. Hidden entirely below two shelves,
 * because a filter with one option is furniture.
 */
function LibraryChips({ categories }: { categories: Array<[string, number]> }) {
  const filter = useUrlFilter()
  const active = filter.get("category", "all")
  const total = categories.reduce((sum, [, count]) => sum + count, 0)
  if (categories.length < 2) return null
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      {[["all", total] as [string, number], ...categories].map(([key, count]) => (
        <button
          key={key}
          type="button"
          aria-pressed={active === key}
          onClick={() => filter.set("category", key)}
          className={cn(
            CATEGORY_CHIP,
            // rounded-full comes after the shared chip class so it wins the
            // merge; the marketplace's category chips stay square.
            "gap-1 rounded-full px-2.5 transition-colors",
            active === key
              ? "border-transparent bg-primary text-primary-foreground"
              : "border-outline-variant text-on-surface-variant hover:text-on-surface",
          )}
        >
          {key}
          <span className="opacity-60">{count}</span>
        </button>
      ))}
    </div>
  )
}

/**
 * The workflow shelf's categories, for the toolbar's chips.
 *
 * Same derivation as the apps shelf and the same shape, so the two produce
 * identical chips: raw category values with counts, biggest shelf first, and
 * nothing invented for a category with nothing in it.
 */
export function useWorkflowShelfCategories(): Array<[string, number]> {
  // Deliberately UNFILTERED and at the endpoint's ceiling: a chip's count has to
  // describe the whole shelf, and it must agree with what the grid renders when
  // that chip is clicked. Counting a 100-row page while the grid fetched a
  // 50-row one is how a chip came to promise 8 and the grid to show 2.
  const { data } = useTemplates({ limit: 200 })
  return useMemo(() => {
    const counts = new Map<string, number>()
    for (const row of data?.items ?? []) {
      const key = (row.category || "other").toLowerCase()
      counts.set(key, (counts.get(key) ?? 0) + 1)
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1])
  }, [data])
}

/**
 * Build your own — one control, all three kinds.
 *
 * The library is where people land when they are looking for something to start
 * from, so it is also where they land when nothing on the shelves fits. Offering
 * only "workflow" there would have quietly made the other two second-class.
 *
 * Agents are listed and disabled rather than hidden: the shelf beside this
 * button already says they are coming, and a menu that omits them would
 * contradict it.
 */
export function BuildYourOwnButton() {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button>
          <Plus />
          Build your own
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-72">
        <DropdownMenuItem asChild>
          <Link href="/workflows/new">
            <Waypoints className="mt-0.5 size-4 shrink-0" />
            <span className="flex flex-col gap-0.5">
              <span className="text-sm font-medium text-on-surface">Workflow</span>
              <span className="text-xs text-on-surface-variant">
                Describe it in chat, or draw the steps yourself
              </span>
            </span>
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem asChild>
          <Link href="/apps/start">
            <Blocks className="mt-0.5 size-4 shrink-0" />
            <span className="flex flex-col gap-0.5">
              <span className="text-sm font-medium text-on-surface">App</span>
              <span className="text-xs text-on-surface-variant">
                Describe what you want to keep track of
              </span>
            </span>
          </Link>
        </DropdownMenuItem>
        <DropdownMenuItem disabled className="items-start">
          <Bot className="mt-0.5 size-4 shrink-0" />
          <span className="flex flex-col gap-0.5">
            <span className="text-sm font-medium">Agent</span>
            <span className="text-xs">Decides what to do rather than following steps — soon</span>
          </span>
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
