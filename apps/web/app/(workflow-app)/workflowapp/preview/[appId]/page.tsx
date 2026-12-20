import { notFound } from "next/navigation"

import { SectionBody } from "@/workflow-app/registry"
import { getGalleryPreview } from "@/workflow-app/server/api"

/**
 * A public app, rendered read-only for the gallery.
 *
 * On the APP surface rather than the platform because rendering an app is this
 * surface's job and the two never import each other — the platform embeds this
 * page. That also means the preview follows the app surface if it moves to its
 * own origin, instead of breaking.
 *
 * `can_run` is false from the endpoint, so every action renders disabled; rows
 * are empty, so nothing here is anyone's real data.
 */
export default async function AppPreviewPage({
  params,
}: {
  params: Promise<{ appId: string }>
}) {
  const { appId } = await params
  const view = await getGalleryPreview(appId)
  if (!view) notFound()

  const ready = view.sections.filter((section) => section.design_status === "ready")
  // The registry renders NOTHING for a spec whose archetype it does not know —
  // that is what keeps old specs from crashing, but it also means a section
  // written in an earlier format draws an empty frame. Detect it here and say
  // so, rather than showing a void the reader has to interpret.
  const renderable = ready.filter(
    (section) => typeof (section.spec as { archetype?: unknown }).archetype === "string",
  )

  return (
    <div className="flex flex-col gap-8 bg-background px-4 py-4">
      {view.sections.length === 0 ? (
        <Notice>This app has no areas yet.</Notice>
      ) : ready.length === 0 ? (
        <Notice>These screens are still being built by their author.</Notice>
      ) : renderable.length === 0 ? (
        <Notice>
          No preview available — this app&apos;s screens were built with an
          earlier format. You&apos;ll see them once it&apos;s installed.
        </Notice>
      ) : (
        renderable.map((section) => (
          <section key={section.id} className="flex flex-col gap-3">
            <h2 className="text-base font-bold text-on-surface">{section.name}</h2>
            <SectionBody
              section={section}
              appId={view.id}
              slug={view.slug}
              canRun={false}
              skeleton
            />
          </section>
        ))
      )}
    </div>
  )
}

/** Centred inside the full-width frame — the pattern Linear, Airtable and
 *  Stripe all use for empty data surfaces: keep the frame, constrain only the
 *  message, so the space reads as intentional rather than as a void. */
function Notice({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-56 items-center justify-center px-6 text-center">
      <p className="max-w-sm text-sm text-muted-foreground">{children}</p>
    </div>
  )
}
