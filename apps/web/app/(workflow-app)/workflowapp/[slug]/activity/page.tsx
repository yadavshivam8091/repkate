import { notFound } from "next/navigation"

import { auth } from "@/lib/auth"

import { AppFrame, AppRail, AppTopBar } from "@/workflow-app/shell/app-shell"
import { ActivityPage } from "@/workflow-app/shell/activity-page"
import { appHealth } from "@/workflow-app/registry/health"
import {
  getAppActivity,
  getAppDashboard,
  getInbox,
  getOwnerName,
} from "@/workflow-app/server/api"

/** The whole story: every run this app performed and every decision a person
 *  made, newest first. Its own page rather than a block at the foot of
 *  Overview, because history is what you come looking for deliberately. */
export default async function AppActivityPage({
  params,
  searchParams,
}: {
  params: Promise<{ slug: string }>
  searchParams: Promise<{ edit?: string }>
}) {
  const { slug } = await params
  const edit = (await searchParams).edit === "1"
  const view = await getAppDashboard(slug)
  if (!view) notFound()

  const [inbox, activity, owner, session] = await Promise.all([
    getInbox(view.id),
    getAppActivity(view.id, 100),
    getOwnerName(),
    auth(),
  ])
  const viewerId = session?.user?.id ?? null
  const paused = view.sections.filter((s) => !s.is_live && s.design_status !== "planned").length

  return (
    <AppFrame view={view}>
      <AppRail view={view} inbox={inbox} owner={owner} current="activity" edit={edit} />
      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopBar
          title="Activity"
          health={appHealth(view, inbox)}
          inbox={inbox}
          off={paused}
        />
        <ActivityPage view={view} entries={activity} viewerId={viewerId} />
      </div>
    </AppFrame>
  )
}
