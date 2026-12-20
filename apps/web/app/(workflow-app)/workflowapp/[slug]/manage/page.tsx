import { notFound } from "next/navigation"

import { auth } from "@/lib/auth"

import { AppFrame, AppRail, AppTopBar } from "@/workflow-app/shell/app-shell"
import { ManagePage } from "@/workflow-app/shell/manage-page"
import { appHealth } from "@/workflow-app/registry/health"
import {
  getAppDashboard,
  getAppMembers,
  getInbox,
  getOwnerName,
} from "@/workflow-app/server/api"

/** How this app is presented: its name, its address, the order of its sections.
 *  What a section DOES is managed in RepKate — see `BehaviourNotice`. */
export default async function AppManagePage({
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

  const [inbox, owner, members, session] = await Promise.all([
    getInbox(view.id),
    getOwnerName(),
    getAppMembers(),
    auth(),
  ])
  const paused = view.sections.filter((s) => !s.is_live && s.design_status !== "planned").length

  return (
    <AppFrame view={view}>
      <AppRail view={view} inbox={inbox} owner={owner} current="manage" edit={edit} />
      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopBar
          title="Manage app"
          health={appHealth(view, inbox)}
          inbox={inbox}
          off={paused}
        />
        <ManagePage
          view={view}
          members={members}
          viewerId={session?.user?.id ?? null}
        />
      </div>
    </AppFrame>
  )
}
