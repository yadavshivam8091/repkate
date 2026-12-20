import { notFound } from "next/navigation"

import { AppFrame, AppRail, AppTopBar } from "@/workflow-app/shell/app-shell"
import { FilesPage } from "@/workflow-app/shell/files-page"
import { appHealth } from "@/workflow-app/registry/health"
import { getAppDashboard, getInbox, getOwnerName } from "@/workflow-app/server/api"

/** What this app produced. Empty until a section writes its first file — see
 *  `FilesPage` for what that depends on. */
export default async function AppFilesPage({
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

  const [inbox, owner] = await Promise.all([getInbox(view.id), getOwnerName()])
  const paused = view.sections.filter((s) => !s.is_live && s.design_status !== "planned").length

  return (
    <AppFrame view={view}>
      <AppRail view={view} inbox={inbox} owner={owner} current="files" edit={edit} />
      <div className="flex min-w-0 flex-1 flex-col">
        <AppTopBar
          title="Files"
          health={appHealth(view, inbox)}
          inbox={inbox}
          off={paused}
        />
        <FilesPage view={view} />
      </div>
    </AppFrame>
  )
}
