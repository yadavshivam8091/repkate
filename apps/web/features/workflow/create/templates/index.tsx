"use client"

import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { useTranslations } from "next-intl"
import {
  ChevronDown,
  FileCheck2,
  Landmark,
  ScrollText,
  ShieldCheck,
  Sparkles,
  type LucideIcon,
} from "lucide-react"

import { useTemplates } from "@/features/workflow/use-templates"
import type { TemplateListItemOut } from "@/lib/api/templates"
import { CardSkeletons } from "@/components/ui/skeleton-card"
import { EmptyState } from "@/components/ui/async-states"
import { Button } from "@/components/ui/button"
import { WorkflowTemplateCard } from "@/features/library/workflow-card"


export type TemplatesGridProps = {
  busyTemplateId?: string | null
  onUse: (template: TemplateListItemOut) => void
  onPreview: (template: TemplateListItemOut) => void
}

const ALL_FILTER = "all"
/** The list endpoint's own MAX_LIMIT. Asking for it means an unfiltered shelf
 *  and its search see the whole catalogue rather than one default page. */
const TEMPLATE_PAGE_CEILING = 200
const FULL_INITIAL = 6 // 2 rows of 3
const FULL_ROW = 3 // one row added per "show more" click

export function TemplatesGrid({
  busyTemplateId,
  onUse,
  onPreview,
}: TemplatesGridProps) {
  const t = useTranslations("templates")

  // category filter + text search (from URL ?q=) + how many cards are revealed
  const urlSearchParams = useSearchParams()
  const searchQuery = urlSearchParams.get("q") ?? ""
  const activeCategory = urlSearchParams.get("category") ?? ALL_FILTER

  // The CATEGORY GOES TO THE SERVER. This used to fetch one default page and
  // filter it in the browser, so picking a category showed only the templates
  // that happened to fall inside that page — "logistics" rendered 2 of its 8 and
  // the thinner shelves rendered nothing at all. The endpoint has always taken
  // `category`; the filter belongs there, not here.
  //
  // `limit` is the API's ceiling so an unfiltered shelf and its search are also
  // complete. Past that ceiling this needs a real cursor walk or a counts
  // endpoint — it is a known limit, not a silent one.
  const { data, isLoading, isError } = useTemplates({
    category: activeCategory === ALL_FILTER ? undefined : activeCategory,
    limit: TEMPLATE_PAGE_CEILING,
  })
  const templates = data?.items ?? []
  const [fullVisibleCount, setFullVisibleCount] = useState(FULL_INITIAL)

  // After clicking "Show more", the newly revealed row renders below the
  // fold and is easy to miss — scroll it into view instead of leaving the
  // user staring at an unchanged viewport. Only fires when the count grew
  // (a real "show more" click), not on the filter/search reset below.
  const showMoreRef = useRef<HTMLDivElement>(null)
  const prevVisibleCountRef = useRef(fullVisibleCount)
  useEffect(() => {
    if (fullVisibleCount > prevVisibleCountRef.current) {
      showMoreRef.current?.scrollIntoView({ behavior: "smooth", block: "end" })
    }
    prevVisibleCountRef.current = fullVisibleCount
  }, [fullVisibleCount])

  // Reset visible count whenever the search query changes.
  useEffect(() => {
    setFullVisibleCount(FULL_INITIAL)
  }, [searchQuery, activeCategory])

  // Which templates to render.
  const q = searchQuery.trim().toLowerCase()
  // Only the text search is client-side now; the category was applied by the
  // server, so re-checking it here would be dead code that hides a mismatch.
  const filtered = templates.filter(
    (tpl) =>
      !q ||
      tpl.name.toLowerCase().includes(q) ||
      (tpl.description ?? "").toLowerCase().includes(q),
  )
  const filteredCount = filtered.length
  const visible = filtered.slice(0, fullVisibleCount)

  return (
      /* No heading, breadcrumb or page padding: this is a SHELF inside the
         Library now, which supplies all three. It used to be the whole
         `/templates` page and carried its own — rendered inside the library that
         was two headings and a breadcrumb pointing at a page that no longer
         exists. */
      <section className="flex w-full flex-col gap-5">
        {/* No filter row and no view toggle. The Library's toolbar owns search
            AND category for every shelf, so this one cannot style its own chips
            differently; and one card shape means there is no second view to
            switch to. The decorative colour blobs went with them — behind
            neutral cards they read as a rendering artefact. */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {isLoading
            ? <CardSkeletons count={6} height="h-[236px]" />
            : visible.map((template) => (
                <WorkflowTemplateCard
                  key={template.id}
                  template={template}
                  busy={busyTemplateId === template.id}
                  onPreview={onPreview}
                  onUse={onUse}
                />
              ))}
        </div>

        {!isLoading && isError ? (
          <p className="text-sm text-destructive">{t("loadError")}</p>
        ) : null}
        {!isLoading && !isError && visible.length === 0 ? (
          <EmptyState
            boxed
            title={searchQuery.trim() ? `Nothing matches "${searchQuery.trim()}"` : t("empty")}
            hint="Try another category, or build your own."
          />
        ) : null}

        {/* Show more — reveals one more row per click */}
        {!isLoading && fullVisibleCount < filteredCount ? (
          <div ref={showMoreRef} className="flex justify-center">
            <button
              onClick={() => setFullVisibleCount((count) => count + FULL_ROW)}
              className="flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-medium text-on-surface-variant transition-colors hover:bg-surface-container hover:text-on-surface"
            >
              <span>{t("showMore")}</span>
              <ChevronDown className="size-4" />
            </button>
          </div>
        ) : null}

        {/* Enterprise promo */}
        <EnterprisePromo />
      </section>
    )
  }



const PROMO_TILES: { id: string; icon: LucideIcon }[] = [
  { id: "gstAudit", icon: FileCheck2 },
  { id: "tdsValidation", icon: ShieldCheck },
  { id: "mcaFiling", icon: ScrollText },
  { id: "legalReview", icon: Landmark },
]

/**
 * The enterprise block under the workflows shelf.
 *
 * Its SIZE is the original design, untouched, and the ground is still grey —
 * `surface-container` (#f7f7f7) rather than `surface-container-high` (#ededed),
 * because the sidebar is #f1f1f1: four units from the old value, so the block
 * read as a piece of navigation that had slid into the page. This grey sits
 * between the white page and the nav instead of landing on top of it.
 *
 * What else changed is only where its colours come from: both buttons were hand-rolled `<Link>`s
 * with their own class strings, and the filled one used `bg-on-surface
 * text-surface` — the text colour used as paint — so it stayed near-black under
 * every theme and inverted into a white slab in dark mode. A bespoke button also
 * cannot inherit a fix made to the real one, which is how this became the only
 * control on the shelf that ignored the theme.
 */
function EnterprisePromo() {
  const t = useTranslations("templates.promo")

  return (
    <div className="relative mt-4 overflow-hidden rounded-3xl bg-surface-container p-10 md:p-14">
      <div className="grid items-stretch gap-10 lg:grid-cols-2">
        {/* Copy */}
        <div className="flex flex-col justify-center gap-0 py-4">
          <span className="inline-flex w-fit items-center gap-1.5 rounded-full bg-primary/12 px-3 py-1 text-[11px] font-semibold uppercase tracking-widest text-primary">
            <Sparkles className="size-3" />
            {t("badge")}
          </span>
          <h2 className="mt-5 text-4xl font-bold tracking-tight text-on-surface">{t("title")}</h2>
          <p className="mt-4 max-w-md text-sm leading-relaxed text-on-surface-variant">
            {t("description")}
          </p>
          <div className="mt-8 flex flex-wrap gap-3">
            {/* The system's Button, at the size this block was drawn for. It
                follows the theme — and any later change to what a button is —
                with every other button in the product. */}
            <Button asChild size="lg" className="px-6 font-semibold">
              <Link href="/workflows/new">{t("primary")}</Link>
            </Button>
            <Button asChild variant="outline" size="lg" className="px-6 font-semibold">
              <Link href="/workflows/new">{t("secondary")}</Link>
            </Button>
          </div>
        </div>

        {/* Feature tiles — aligned 2×2 */}
        <div className="grid grid-cols-2 grid-rows-2 gap-4">
          {PROMO_TILES.map((tile) => {
            const TileIcon = tile.icon
            return (
              <div
                key={tile.id}
                className="flex min-h-[160px] flex-col items-center justify-center gap-4 rounded-2xl bg-card p-6 text-center shadow-sm"
              >
                <div className="flex size-12 items-center justify-center rounded-xl bg-primary/10">
                  <TileIcon className="size-5 text-primary" />
                </div>
                <span className="text-sm font-semibold text-on-surface">
                  {t(`tiles.${tile.id}`)}
                </span>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )
}

