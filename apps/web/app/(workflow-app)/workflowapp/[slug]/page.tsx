import { notFound } from "next/navigation"

import { auth } from "@/lib/auth"

import { WorkflowAppShell } from "@/workflow-app/shell/app-shell"
import {
  getAppActivity,
  getAppDashboard,
  getInbox,
  getOwnerName,
} from "@/workflow-app/server/api"

/**
 * Server-rendered workflow app. The view is fetched here, on the server, so the
 * resolved payload never reaches the browser — only this component's HTML does.
 */
export default async function WorkflowAppPage({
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
  // Both depend only on the app id, so they go together rather than in series.
  const [inbox, activity, owner, session] = await Promise.all([
    getInbox(view.id),
    getAppActivity(view.id),
    getOwnerName(),
    auth(),
  ])
  return (
    <WorkflowAppShell
      view={view}
      inbox={inbox}
      activity={activity}
      owner={owner}
      viewerId={session?.user?.id ?? null}
      edit={edit}
    />
  )
}
