import Link from "next/link"
import { notFound } from "next/navigation"

import { auth } from "@/lib/auth"

import { SectionPanel } from "@/workflow-app/sections/section-panel"
import { AppFrame, AppRail, AppTopBar } from "@/workflow-app/shell/app-shell"
import { ActivityTable } from "@/workflow-app/registry/activity-table"
import { appHealth } from "@/workflow-app/registry/health"
import {
  getAppActivity,
  getAppDashboard,
  getInbox,
  getOwnerName,
} from "@/workflow-app/server/api"

/** One section, on its own page.
 *
 *  The rail used to scroll to an anchor on Overview, which meant twelve
 *  sections were one very long page and "Overview" was whatever happened to be
 *  at the top. A rail entry should be a place. */
export default async function AppSectionPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string; sectionId: string }>
  searchParams: Promise<{ embed?: string; edit?: string; layout?: string }>
}) {
  const { slug, sectionId } = await params
  // Framed by the builder, which draws its own rail and header: the app's own
  // chrome would then appear twice on one screen.
  const query = await searchParams
  const embed = query.embed === "1"
  const edit = query.edit === "1"
  const view = await getAppDashboard(slug)
  if (!view) notFound()
  const section = view.sections.find((candidate) => candidate.id === sectionId)
  if (!section) notFound()

  const [inbox, activity, owner, session] = await Promise.all([
    getInbox(view.id),
    getAppActivity(view.id, 40),
    getOwnerName(),
    auth(),
  ])
  const mine = activity.filter((entry) => entry.section_id === section.id).slice(0, 10)
  const paused = view.sections.filter((s) => !s.is_live && s.design_status !== "planned").length

  const body = (
    <main className="flex w-full flex-col gap-6 px-6 py-8 md:px-10">
          <SectionPanel
            section={section}
            appId={view.id}
            slug={view.slug}
            canRunApp={view.can_run}
            role={view.role}
            fixture={query.layout ?? null}
          />

          {/* Always shown, always a table with its headers — a block that
              disappears when a section is quiet makes the page look different
              for reasons a person cannot explain. */}
          <section className="card-raised rounded-xl border border-outline-variant bg-card">
            <header className="flex flex-wrap items-center gap-3 px-4 py-3">
              <h2 className="ui-panel-title">Activity</h2>
              <Link
                href={`/workflowapp/${view.slug}/activity`}
                className="ml-auto text-xs font-medium text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline"
              >
                View all →
              </Link>
            </header>
            {mine.length === 0 ? (
              <p className="px-4 pb-4 text-sm text-on-surface-variant">
                Nothing has happened in this section yet.
              </p>
            ) : (
              <ActivityTable
                entries={mine}
                viewerId={session?.user?.id ?? null}
                showWhere={false}
              />
            )}
          </section>
    </main>
  )

  if (embed) return <AppFrame view={view}>{body}</AppFrame>

  return (
    <AppFrame view={view}>
      <AppRail view={view} inbox={inbox} owner={owner} current={section.id} edit={edit} />
      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopBar
          title={section.name}
          health={appHealth(view, inbox)}
          inbox={inbox}
          off={paused}
        />
        {body}
      </div>
    </AppFrame>
  )
}
