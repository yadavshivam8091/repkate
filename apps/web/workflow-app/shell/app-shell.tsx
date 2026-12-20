import {
  CalendarDays,
  FileBox,
  LayoutGrid,
  LayoutList,
  ListOrdered,
  Settings,
  Sliders,
} from "lucide-react"

import Link from "next/link"

import { PageHeading } from "@/components/ui/page-heading"
import { AppTiles } from "@/workflow-app/registry/app-tiles"
import { appHealth } from "@/workflow-app/registry/health"
import { NeedsYou } from "@/workflow-app/registry/needs-you"
import { overviewTiles, stageStrips } from "@/workflow-app/registry/overview"
import { StageTiles } from "@/workflow-app/registry/stage-tiles"
import { TrendCard } from "@/workflow-app/registry/trend"
import { ActivityTable } from "@/workflow-app/registry/activity-table"
import { sectionCtx } from "@/workflow-app/render/context"
import { LayoutRenderer } from "@/workflow-app/render/walk"
import type { ActivityEntry, AppView, InboxItem } from "@/workflow-app/server/api"
import { platformUrl } from "@/lib/app-urls"
import { cn } from "@/lib/utils"
import { accentCss, resolveAccent } from "./accent"
import { AppChrome } from "./app-chrome"
import { AddSectionEntry } from "./add-section-entry"
import { LeaveForSettings } from "./leave-for-settings"
import { KIND_ICON } from "./kind-icon"
import { Rail, RailBrand, RailGroup, RailLink } from "./rail"

/** How many activity rows Overview shows before "View all". Five: the table's
 *  header costs a row of height either way, so three looked stunted under it —
 *  and past five the page becomes a log. */
const ACTIVITY_PREVIEW = 5

/** Keep the builder's Edit flag on an in-app link, so it survives navigation. */
const withEdit = (path: string, edit: boolean) => (edit ? `${path}?edit=1` : path)

/**
 * The app, server-rendered, in the platform's own composition order.
 *
 * That order is not a preference: `features/dashboard/index.tsx` already
 * establishes it — cards, then what needs a person, then one table of the
 * automations, then the long tail of what happened. An app surface that
 * arranged the same information differently would make a person re-learn a
 * page they already know. The content is the app's; the shape is the
 * platform's.
 */
export function WorkflowAppShell({
  view,
  inbox,
  activity,
  owner,
  viewerId,
  edit = false,
}: {
  view: AppView
  inbox: InboxItem[]
  activity: ActivityEntry[]
  owner: string | null
  viewerId: string | null
  /** Framed by the builder in Edit mode — see `AppRail`. */
  edit?: boolean
}) {
  const health = appHealth(view, inbox)
  // Built and not switched on yet — a state to show, never an alarm. Planned
  // sections are not counted: nothing is expected of them yet.
  const offCount = view.sections.filter(
    (section) => !section.is_live && section.design_status !== "planned",
  ).length
  const at = (path: string) => withEdit(path, edit)
  const strips = stageStrips(view)
  // interface.v2: a composed home page replaces the fixed composition below.
  const overview = view.spec?.overview ?? null

  return (
    <AppFrame view={view}>
      <AppRail view={view} inbox={inbox} owner={owner} current="overview" edit={edit} />

      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopBar title="Overview" health={health} inbox={inbox} off={offCount} />

        {/* Same padding and gap as the platform dashboard's own container. */}
        <main className="flex w-full flex-col gap-6 px-6 py-8 md:px-10">
          <PageHeading
            title="Overview"
            description={view.description ?? "Here's what this app did today."}
            action={
              <span className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-primary/10 px-3 text-sm font-medium text-primary ring-1 ring-primary/20">
                <CalendarDays className="size-4" />
                {new Date().toLocaleDateString(undefined, {
                  day: "numeric",
                  month: "long",
                  year: "numeric",
                })}
              </span>
            }
          />

          {overview ? (
            <LayoutRenderer
              iface={overview}
              ctx={{
                appId: view.id,
                slug: view.slug,
                role: view.role,
                canRun: view.can_run,
                skeleton: false,
                section: null,
                sections: view.sections.map(sectionCtx),
              }}
            />
          ) : (
            <>
          {/* ① The figures. Nothing shares this row — four cards at ~285px
              rather than the 209px they got when the trend sat beside them. */}
          <AppTiles tiles={overviewTiles(view)} />

          {/* ①½ Where things stand, per section that moves rows through stages. */}
          {strips.length ? (
            <section className="flex flex-col gap-3 rounded-xl border border-outline-variant bg-card px-4 py-3">
              {strips.map((strip) => (
                <div key={strip.id} className="flex flex-wrap items-center gap-3">
                  <Link
                    href={at(`/workflowapp/${view.slug}/sections/${strip.id}`)}
                    className="text-sm font-medium hover:text-primary"
                  >
                    {strip.name}
                  </Link>
                  <StageTiles tiles={strip.tiles} />
                </div>
              ))}
            </section>
          ) : null}

          {/* ② The fortnight, its own row: a wide short band, not a tall card
              repeating a figure the cards already show. */}
          <TrendCard points={view.trend} />

          {/* ③ Conditional: hidden entirely when nothing is waiting. */}
          <NeedsYou items={inbox} appId={view.id} slug={view.slug} canRespond={view.can_run} />

          {/* ④ What just happened. Boxed like every block above it — it was the
              one unframed thing on the page, which is what made the foot of it
              fall apart. The sections table that used to sit here is gone: the
              rail already lists every section, and each has its own page. */}
          <section className="card-raised rounded-xl border border-outline-variant bg-card">
            <header className="flex flex-wrap items-center gap-3 px-4 py-3">
              <h2 className="ui-panel-title">Recent activity</h2>
              <Link
                href={at(`/workflowapp/${view.slug}/activity`)}
                className="ml-auto text-xs font-medium text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline"
              >
                View all →
              </Link>
            </header>
            {activity.length === 0 ? (
              <p className="px-4 pb-4 text-sm text-on-surface-variant">
                Nothing has happened here yet.
              </p>
            ) : (
              <ActivityTable
                entries={activity.slice(0, ACTIVITY_PREVIEW)}
                viewerId={viewerId}
              />
            )}
          </section>
            </>
          )}
        </main>
      </div>
    </AppFrame>
  )
}

/** The root every app page shares: the app's accent as scoped token overrides,
 *  so links, buttons, the rail's active row and tiles all wear it, light and dark. */
export function AppFrame({
  view,
  className,
  children,
}: {
  view: { id: string; accent?: string | null }
  className?: string
  children: React.ReactNode
}) {
  const hue = resolveAccent(view)
  return (
    <div data-app-accent={hue} className={cn("flex min-h-screen bg-background", className)}>
      <style dangerouslySetInnerHTML={{ __html: accentCss(hue) }} />
      {children}
    </div>
  )
}

/**
 * The rail, shared by every page of the app so the nav never moves between
 * them. `current` is the page you are on — the only thing that differs.
 */
export function AppRail({
  view,
  inbox,
  owner,
  current,
  edit = false,
}: {
  view: AppView
  inbox: InboxItem[]
  /** The business, or the person. Null for an account with neither set. */
  owner: string | null
  current: "overview" | "activity" | "files" | "manage" | string
  /** The builder is framing this app in Edit mode. The rail is drawn exactly
   *  as the team sees it, plus `Add section` under the sections — and every
   *  internal link keeps the flag, so it survives moving around the app. */
  edit?: boolean
}) {
  const at = (path: string) => withEdit(path, edit)
  return (
    <Rail>
      <RailBrand app={view} owner={owner} />

      <RailGroup label="Workspace">
        <RailLink
          href={at(`/workflowapp/${view.slug}`)}
          icon={<LayoutGrid />}
          label="Overview"
          current={current === "overview"}
        />
        {view.sections.map((section) => {
          const Icon = KIND_ICON[section.kind] ?? KIND_ICON.workflow
          const waiting =
            section.attention_rows +
            inbox.filter((item) => item.section_id === section.id).length
          return (
            <RailLink
              key={section.id}
              href={at(`/workflowapp/${view.slug}/sections/${section.id}`)}
              icon={<Icon />}
              label={section.name}
              count={waiting}
              tone={waiting ? "urgent" : "plain"}
              current={current === section.id}
              // Inside the builder, opening a section also points the chat at
              // it ("change THIS") — same channel `Add section` uses.
              focusOnOpen={edit ? { sectionId: section.id, name: section.name } : undefined}
            />
          )
        })}
        {edit ? <AddSectionEntry /> : null}
      </RailGroup>

      <RailGroup label="Record">
        <RailLink
          href={at(`/workflowapp/${view.slug}/activity`)}
          icon={<ListOrdered />}
          label="Activity"
          current={current === "activity"}
        />
        <RailLink
          href={at(`/workflowapp/${view.slug}/files`)}
          icon={<FileBox />}
          label="Files"
          current={current === "files"}
        />
      </RailGroup>

      {/* Directly under Record rather than pinned to the foot: managing the app
          is something a person does deliberately from the nav, not a utility
          swept to the bottom edge. Only once the app is PUBLISHED and seen on
          its own: a draft has nothing to manage yet, and inside the builder's
          frame the builder's own bar already holds settings and the way back. */}
      {view.status === "active" && !edit ? (
      <RailGroup label="Manage">
        <RailLink
          href={at(`/workflowapp/${view.slug}/manage`)}
          icon={<Sliders />}
          label="Manage app"
          current={current === "manage"}
        />
        {/* Asks before it goes. Nothing inside an app leaves it silently. */}
        <LeaveForSettings>
          <Settings />
        </LeaveForSettings>
        {/* The way back to the builder. A direct link rather than a dialog:
            its label already names where it goes, which is the whole point of
            the confirmation Settings needs. */}
        <RailLink
          href={platformUrl("/apps")}
          icon={<LayoutList />}
          label="Go to RepKate"
          external
        />
      </RailGroup>
      ) : null}
    </Rail>
  )
}

/** h-16, matching the platform's TopNav exactly — an app's header sitting two
 *  pixels off the platform's is the kind of drift a person feels without being
 *  able to name. */
export function AppTopBar({
  title,
  health,
  inbox,
  off = 0,
}: {
  title: string
  health: ReturnType<typeof appHealth>
  inbox: InboxItem[]
  /** Built but not switched on yet — stated plainly, never as an alarm. */
  off?: number
}) {
  return (
    <header className="sticky top-0 z-10 flex h-16 shrink-0 items-center gap-4 border-b border-border bg-background px-4 md:px-6">
      <span className="truncate text-sm font-medium">{title}</span>

      {health === "dormant" && off ? (
        <span className="shrink-0 text-xs font-medium text-muted-foreground">
          {off} not switched on
        </span>
      ) : health === "attention" && inbox.length > 0 ? (
        <span className="shrink-0 text-xs font-medium text-amber-600 dark:text-amber-500">
          {inbox.length} need{inbox.length === 1 ? "s" : ""} you
        </span>
      ) : null}

      <AppChrome />
    </header>
  )
}
