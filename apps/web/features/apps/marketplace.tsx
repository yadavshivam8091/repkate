"use client"

/**
 * The Library's Apps shelf — apps other teams published, as cards.
 *
 * Cards here and rows on `/apps` is not an inconsistency: browsing is deciding
 * whether you WANT a thing, which needs its picture and its pitch; managing is
 * finding one you already have, which needs density.
 *
 * It has moved twice for the same reason. It began as a tab on the apps page,
 * where nobody opened it — a shop filed inside a filing cabinet. It then had its
 * own route, which made it a second shop beside the template library. Now the
 * library IS the shop, and this is one of its shelves; `/apps/marketplace`
 * redirects here so old links keep working.
 */

import { useMemo } from "react"
import { useSearchParams } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { ArrowRight, LayoutGrid } from "lucide-react"

import { listGallery, type GalleryItem } from "@/lib/api/apps"
import { useGallery } from "@/lib/hooks/queries"
import { CardSkeletons } from "@/components/ui/skeleton-card"
import { EmptyState } from "@/components/ui/async-states"
import { AppGlyph } from "@/components/ui/app-glyph"
import { LibraryCard } from "@/features/library/library-card"

/**
 * The shelves' categories, for the toolbar's chips.
 *
 * Derived from what loaded rather than from the nine the picker offers: a shelf
 * of twelve apps showing nine chips, six of which return nothing, is a filter
 * that mostly lies. Counts ignore the search box on purpose — chips that
 * renumber as you type make you doubt both.
 */
export function useAppShelfCategories(): Array<[string, number]> {
  const { data } = useGallery()
  return useMemo(() => {
    const counts = new Map<string, number>()
    for (const item of data ?? []) {
      const key = item.category ?? "other"
      counts.set(key, (counts.get(key) ?? 0) + 1)
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1])
  }, [data])
}

export function AppsLibrary() {
  /** Search comes from the Library's own toolbar, as `?q=` — one box for all
   *  three shelves rather than each growing its own. */
  const searchParams = useSearchParams()
  const query = searchParams.get("q") ?? ""
  const category = searchParams.get("category") ?? "all"
  const { data, isLoading, isError } = useGallery()

  const items = useMemo(() => {
    const needle = query.trim().toLowerCase()
    return (data ?? []).filter(
      (item) =>
        (category === "all" || (item.category ?? "other") === category) &&
        (needle === "" ||
          item.name.toLowerCase().includes(needle) ||
          (item.description ?? "").toLowerCase().includes(needle) ||
          // Section names ARE what an app does, so they are the useful match.
          item.sections.some((section) => section.name.toLowerCase().includes(needle))),
    )
  }, [data, query, category])

  const chrome = (children: React.ReactNode) => <>{children}</>

  if (isError)
    return chrome(<p className="text-sm text-destructive">Couldn&apos;t load the marketplace.</p>)
  if (isLoading) {
    return chrome(
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
        <CardSkeletons count={3} height="h-[236px]" />
      </div>,
    )
  }
  if (items.length === 0) {
    return chrome(
      <EmptyState
        boxed
        icon={LayoutGrid}
        title={
          query
            ? "Nothing matches that search"
            : category !== "all"
              ? `Nothing in ${category} yet`
              : "Nothing published yet"
        }
        hint="Any of your live apps can be listed from its own page — open it and choose “List on marketplace”."
      />,
    )
  }

  return chrome(
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((item) => (
        <GalleryCard key={item.id} item={item} />
      ))}
    </div>,
  )
}

/**
 * One published app, mapped onto the library's card.
 *
 * The layout lives in `LibraryCard` so an app and a workflow template cannot
 * look like two products under one set of tabs. What stays here is what is
 * specific to an app: that the whole card goes to the LISTING (the safe act,
 * where the pitch lives) while Install is the explicit second choice, and that
 * an installed app offers "Install again" de-emphasised — allowed, rarely meant.
 */
function GalleryCard({ item }: { item: GalleryItem }) {
  return (
    <LibraryCard
      tile={<AppGlyph app={item} size="md" />}
      name={item.name}
      meta={[
        item.category ?? "Other",
        `${item.sections.length} ${item.sections.length === 1 ? "part" : "parts"}`,
        item.step_count > 0 ? `${item.step_count} steps` : null,
      ]
        .filter(Boolean)
        .join(" · ")}
      description={
        item.description ?? `Runs ${item.sections.map((section) => section.name).join(" and ")}.`
      }
      bullets={item.sections.map((section) => section.name)}
      providers={item.providers}
      featured={item.featured}
      owned={item.installed ? "Installed here" : item.is_mine ? "Yours" : null}
      footnote={
        item.install_count > 0
          ? `${item.install_count} ${item.install_count === 1 ? "team" : "teams"} running it`
          : "No installs yet"
      }
      href={`/apps/gallery/${item.id}`}
      secondary={{ label: "View", href: `/apps/gallery/${item.id}` }}
      primary={{
        label: item.installed ? "Install again" : "Install",
        href: `/apps/new?clone=${encodeURIComponent(item.id)}`,
        icon: item.installed ? undefined : <ArrowRight className="size-3.5" />,
      }}
    />
  )
}
