"use client"

import Link from "next/link"
import { ArrowRight, Blocks, TriangleAlert } from "lucide-react"

import { CardSkeletons } from "@/components/ui/skeleton-card"
import { EmptyState } from "@/components/ui/async-states"
import { AppGlyph } from "@/components/ui/app-glyph"
import { CreateAppButton, CreateAppTile } from "@/features/apps/create-app-button"
import { SectionHeader } from "@/components/ui/section-header"
import { type AppListItem } from "@/lib/api/apps"
import { useApps } from "@/lib/hooks/queries"
import { appUrl } from "@/lib/app-urls"
import { cn } from "@/lib/utils"

/**
 * Apps sit ABOVE the automations table on purpose: an app is the OUTCOME, a
 * workflow is the machinery. Someone checking in wants "is my desk okay?"
 * before "which workflow ran". It is also the thing the reference dashboard
 * has no equivalent of.
 *
 * Cards rather than a table because apps are containers — few, named, opened —
 * where workflows and agents are executables you scan for health.
 */
function AppCard({ app }: { app: AppListItem }) {
  const dormant = app.has_dormant_section

  return (
    <Link
      href={appUrl(app.slug)}
      className="card-raised card-raised-hover group flex flex-col overflow-hidden rounded-xl bg-card border border-outline-variant"
    >
      <div className="flex flex-1 flex-col gap-3 p-3.5">
        <div className="flex items-start gap-2.5">
          {/* The app's tile: its glyph on its colour, initials when it has no
              glyph. All the colour lives here — the card body stays neutral,
              which is what keeps a row of four looking like a product rather
              than a palette. */}
          <AppGlyph app={app} size="md" />
          <span className="flex min-w-0 flex-col pt-0.5">
            <span className="truncate text-sm font-medium text-on-surface">
              {app.name}
            </span>
            <span className="truncate text-xs text-on-surface-variant">
              {app.section_count} {app.section_count === 1 ? "area" : "areas"}
            </span>
          </span>
        </div>

        {/* Reserved even when empty, so cards in a row end at one height.
            Apps created before the description field existed have none. */}
        <p className="line-clamp-2 min-h-8 text-xs leading-4 text-on-surface-variant">
          {app.description ?? "No description yet — add one so your team knows what this app does."}
        </p>

        {/* The card's next useful action, not a status label — a healthy app
            has nothing to report, so the slot becomes the way in.
            Colour follows the THEME here, not the app: this is an action, and
            actions are what the theme accent is for. A dormant section
            overrides it, because a warning outranks a brand colour. */}
        <span
          className={cn(
            "mt-auto flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium transition-all group-hover:shadow-sm",
            // Resting: a tinted hint. On card hover it FILLS IN and becomes a
            // real button — the strip cannot hover on its own (the whole card
            // is the link), so `group-hover` is what gives it the affordance.
            dormant
              ? "bg-amber-500/10 text-amber-700 group-hover:bg-amber-500 group-hover:text-white dark:text-amber-500 dark:group-hover:text-amber-950"
              : "bg-primary/10 text-primary group-hover:bg-primary group-hover:text-primary-foreground",
          )}
        >
          {dormant ? <TriangleAlert className="size-3.5 shrink-0" /> : null}
          {dormant ? "Finish setup" : "Open app"}
          <ArrowRight className="ml-auto size-3.5 shrink-0 transition-transform group-hover:translate-x-0.5" />
        </span>
      </div>
    </Link>
  )
}

export function AppsRow() {
  const { data, isLoading } = useApps()

  const apps = data ?? []

  return (
    <section className="flex flex-col gap-3">
      <SectionHeader
        icon={Blocks}
        title="Your apps"
        action={apps.length > 0 ? (<Link
            href="/apps"
            className="text-xs font-medium text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline"
          >
            View all →
          </Link>) : null}
      />

      {/* Nothing yet: one clear invitation, not a grid of dashed boxes. The
          "＋ New app" tile below is an afterthought NEXT TO apps — on its own
          it reads as an empty grid rather than a starting point. */}
      {!isLoading && apps.length === 0 ? (
        <EmptyState
          boxed
          icon={Blocks}
          title="No apps yet"
          hint="An app packages your workflows into one place for your team."
          action={<CreateAppButton label="Create new app" />}
        />
      ) : (
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {isLoading ? (
          <CardSkeletons count={3} height="h-[168px]" />
        ) : (
          apps.slice(0, 3).map((app) => <AppCard key={app.id} app={app} />)
        )}

        {/* Always last, so the row reads as "your apps, and one more" rather
            than a grid with a hole in it. */}
        {!isLoading ? (
          <CreateAppTile />
        ) : null}
      </div>
      )}
    </section>
  )
}
