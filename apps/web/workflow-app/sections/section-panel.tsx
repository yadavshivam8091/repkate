import { AlertTriangle } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Spinner } from "@/components/ui/spinner"
import { SectionBody } from "@/workflow-app/registry"
import { sectionCtx } from "@/workflow-app/render/context"
import { LiveScreen } from "@/workflow-app/render/live-screen"
import { ReviewBanner } from "@/workflow-app/registry/review-banner"
import type { SectionView } from "@/workflow-app/server/api"

/**
 * One section, server-rendered. Four states, and each one is honest:
 * being designed · design failed · paused · ready.
 */
export function SectionPanel({
  section,
  appId,
  slug,
  canRunApp,
  role = null,
  fixture = null,
}: {
  section: SectionView
  appId: string
  slug: string
  canRunApp: boolean
  role?: string | null
  /** Dev only: `?layout=<name>` renders a fixture interface. */
  fixture?: string | null
}) {
  return (
    <section className="flex flex-col gap-4">
      <header className="flex items-center gap-3">
        <h2 className="text-base font-bold">{section.name}</h2>
        {section.is_live ? null : (
          /* "Paused" claimed someone stopped it. Usually nobody did — it was
             never finished, which is a different thing to do about it. */
          section.design_status === "planned" ? (
            /* Proposed, not built: nothing is wrong with it yet, so no alarm —
               a plain label saying what it is. */
            <Badge variant="outline">Planned</Badge>
          ) : section.design_status === "unpublished" ? (
            /* Built, waiting to be switched on: also not an alarm. */
            <Badge variant="outline">Not switched on</Badge>
          ) : (
          <Badge variant="destructive" className="gap-1">
            <AlertTriangle className="size-3" />
            Switched off
          </Badge>
          )
        )}
        {section.attention_rows > 0 ? (
          <span className="text-xs text-amber-600 dark:text-amber-400">
            {section.attention_rows} need{section.attention_rows === 1 ? "s" : ""} you
          </span>
        ) : null}
      </header>

      {section.needs_review && section.is_live ? (
        <ReviewBanner appId={appId} sectionId={section.id} slug={slug} />
      ) : null}

      {section.is_live || section.design_status === "planned" ? null : section.design_status ===
        "unpublished" ? (
        <p className="rounded-xl border border-dashed border-outline-variant bg-surface-container-low px-4 py-3 text-sm text-on-surface-variant">
          Built, not switched on yet — turn it on to start collecting real rows.
        </p>
      ) : (
        <p className="rounded-xl border border-dashed border-outline-variant bg-surface-container-low px-4 py-3 text-sm text-on-surface-variant">
          {section.dormant_reason ?? "This is not running"}. What it has done stays
          readable below.
        </p>
      )}

      {/* While the builder is composing this screen, its blocks land here one
          at a time; the saved section below is what shows the rest of the time. */}
      <LiveScreen
        section={section.name}
        ctx={{
          appId,
          slug,
          role,
          canRun: canRunApp,
          skeleton: true,
          section: sectionCtx(section),
          sections: [sectionCtx(section)],
        }}
      >
        {body(section, appId, slug, canRunApp, role, fixture)}
      </LiveScreen>
    </section>
  )
}

function body(
  section: SectionView,
  appId: string,
  slug: string,
  canRunApp: boolean,
  role: string | null,
  fixture: string | null,
) {
  // The app as PROPOSED: the plan's spec, drawn with sample rows so the person
  // accepts something they can see. Nothing here is real data, and the pill
  // says so. The same renderer draws it once it is built — no second design.
  if (section.design_status === "planned") {
    return (
      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-[11px] font-semibold text-primary">
            sample data
          </span>
          <span className="text-xs text-muted-foreground">
            This is a preview — Build it to make it real.
          </span>
        </div>
        <SectionBody section={section} appId={appId} slug={slug} canRun={false} skeleton role={role} fixture={fixture} />
      </div>
    )
  }
  if (section.design_status === "pending") {
    return (
      <p className="flex items-center gap-2 rounded-xl border border-outline-variant px-4 py-6 text-sm text-muted-foreground">
        <Spinner className="size-4" />
        Designing this section…
      </p>
    )
  }
  // Built from a plan and waiting to be switched on: the plan's sample rows
  // stay, labelled, until the first real one lands — an app that went blank
  // the moment it was built read as broken, not as new.
  if (builtNotOn(section)) {
    return (
      <div className="flex flex-col gap-3">
        <div className="flex items-center gap-2">
          <span className="rounded-full bg-primary/10 px-2.5 py-0.5 text-[11px] font-semibold text-primary">
            sample data
          </span>
          <span className="text-xs text-muted-foreground">
            Real rows replace these once it is switched on.
          </span>
        </div>
        <SectionBody section={section} appId={appId} slug={slug} canRun={false} skeleton role={role} fixture={fixture} />
      </div>
    )
  }
  // Built without a plan's sample rows to keep (nothing is designed against a
  // part that isn't live yet). Kept apart from `failed` — a section nobody had
  // switched on used to read identically to one that was actually broken.
  if (section.design_status === "unpublished") {
    return (
      <p className="rounded-xl border border-outline-variant bg-surface-container-low px-4 py-6 text-sm text-muted-foreground">
        This fills in once it is switched on.
      </p>
    )
  }
  // No invented screen on failure: a generic one would be the very thing this
  // product exists to avoid, so the reason is shown instead.
  if (section.design_status === "failed") {
    return (
      <p className="rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm text-destructive">
        {section.design_error ?? "This section could not be designed."}
      </p>
    )
  }
  return (
    <SectionBody
      section={section}
      appId={appId}
      slug={slug}
      canRun={canRunApp && section.is_live}
      role={role}
      fixture={fixture}
    />
  )
}

/** Built (it has a design to draw) but its part is not live yet — as opposed
 *  to a section that was never set up at all, which has no spec to show. */
function builtNotOn(section: SectionView): boolean {
  return (
    !section.is_live &&
    section.design_status === "unpublished" &&
    Boolean(section.spec?.archetype)
  )
}
