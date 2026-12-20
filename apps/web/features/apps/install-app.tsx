"use client"

import { useMemo } from "react"
import { useRouter } from "next/navigation"
import { useQuery } from "@tanstack/react-query"

import { Button } from "@/components/ui/button"
import { TriangleAlert } from "lucide-react"

import { EmptyState } from "@/components/ui/async-states"
import { Spinner } from "@/components/ui/spinner"
import { connectorUsage, stepsOf } from "@/features/apps/app-flow"
import { AppOverviewHeader, AppOverviewParts } from "@/features/apps/app-overview"
import {
  columnsOf,
  GalleryPreviewButton,
  stagesOf,
  useGalleryPreview,
} from "@/features/apps/gallery-preview"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import {
  getGallerySetup,
} from "@/lib/api/apps"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"

/**
 * Adding an app from the gallery — one setup card per part, then the copy.
 *
 * Asked BEFORE anything is created, so the app arrives with its values in place
 * instead of as drafts full of blanks the user has just been asked about.
 * Connections are deliberately not asked here: they repeat across parts and
 * would send the user through OAuth mid-form. They come once, at Publish.
 *
 * A part that cannot be copied says so and is dropped from the install rather
 * than arriving broken.
 */
/** Four steps, each with a sentence. Step 2 is the one that matters: it states
 *  the deferred-connection decision, which the page used to be silent about. */
const HOW_IT_WORKS = [
  {
    title: "Install it",
    body: "You get your own copy as drafts. The original is untouched.",
  },
  {
    title: "Connect your accounts",
    body: "Asked once, at publish — not part-way through a form.",
  },
  {
    title: "Publish to switch it on",
    body: "From then on it runs on its own, on its own schedule.",
  },
  {
    title: "Approve when it asks",
    body: "Anything needing a person waits in the app's inbox.",
  },
]

export function InstallApp({ appId, appName }: { appId: string; appName: string }) {
  const router = useRouter()

  const { data: cards, isLoading, error } = useQuery({
    queryKey: ["apps", "gallery", appId, "setup"],
    queryFn: () => getGallerySetup(appId),
    // Deterministic: the same app always produces the same cards.
    staleTime: Infinity,
  })

  /**
   * Every account this app touches, from the plan's own capability refs.
   *
   * NOT from clarifications, which was the first attempt: a clarification only
   * exists for something MISSING, so that list silently omitted every account
   * you already had — showing a partial picture as if it were the whole one.
   * The refs describe the app itself, so this is complete either way.
   *
   * No per-connector "already connected" mark: nothing in the payload says so.
   * `ClarificationItem` has no connector field (checked both the TS contract and
   * shared/interactions/items.py), so a "you'll add this" badge would have been
   * guesswork — and the "What happens next" panel already states that accounts
   * are connected after installing.
   */
  const connectors = useMemo(() => {
    const merged = new Map<string, string[]>()
    for (const card of cards ?? []) {
      for (const entry of connectorUsage(stepsOf(card.operations ?? []))) {
        const uses = merged.get(entry.provider) ?? []
        for (const use of entry.uses) if (!uses.includes(use)) uses.push(use)
        merged.set(entry.provider, uses)
      }
    }
    return [...merged.entries()].map(([provider, uses]) => ({ provider, uses }))
  }, [cards])

  // One request, two consumers: the listing reads the app's own identity and
  // each section's authored detail from the same payload the preview renders.
  const preview = useGalleryPreview(appId)
  const description = preview.data?.description ?? null
  // The list gave a name for the route; the app's own record is authoritative
  // once it arrives, and it is what the description belongs to.
  const name = preview.data?.name ?? appName
  const sectionDetail = useMemo(() => {
    const byName = new Map<string, { stages: string[]; columns: string[] }>()
    for (const section of preview.data?.sections ?? []) {
      byName.set(section.name, {
        stages: stagesOf(section),
        columns: columnsOf(section.spec),
      })
    }
    return byName
  }, [preview.data])


  /** What installing actually creates — one workflow per copyable area. */
  const totals = useMemo(() => {
    const steps = (cards ?? [])
      .filter((card) => !card.error)
      .reduce((sum, card) => sum + stepsOf(card.operations ?? []).length, 0)
    return { workflows: (cards ?? []).filter((card) => !card.error).length, steps }
  }, [cards])

  const usable = (cards ?? []).filter((card) => !card.error)
  const broken = (cards ?? []).filter((card) => card.error)

  /**
   * Installing is the SAME five-step flow as picking a ready-made app from the
   * start dialog: `/apps/new?clone=…`, seeded from this app.
   *
   * It used to copy immediately and drop you on the app's page, which meant one
   * of two routes to the identical outcome skipped naming, configuring and
   * connecting entirely — and the two could not stay in step as either changed.
   */
  const install = () => router.push(`/apps/new?clone=${encodeURIComponent(appId)}`)

  if (isLoading) {
    return (
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Spinner className="size-3.5" />
        Working out what {appName} needs…
      </p>
    )
  }
  if (error || !cards?.length) {
    return <p className="text-sm text-destructive">Couldn&apos;t open this app.</p>
  }


  const overviewApp = {
    id: appId,
    name,
    description,
    icon: preview.data?.icon,
    accent: preview.data?.accent,
    parts: usable.map((row) => {
      const steps = stepsOf((row.operations ?? []) as WorkflowOperation[])
      return {
        key: row.section_id,
        name: row.name,
        steps,
        providers: connectorUsage(steps).map((entry) => entry.provider),
        stages: sectionDetail.get(row.name)?.stages ?? [],
        columns: sectionDetail.get(row.name)?.columns ?? [],
      }
    }),
  }

  return (
    <div className="flex w-full flex-col">
      {/* Plain header, no accent band. The tint was the app's own colour as a
          full-width wash; on a page that is mostly reading it added nothing the
          icon tile does not already say, and it put colour where the eye should
          be going to the content. Identity stays in the tile. */}
      {/* HEADER — filled with the app's own colour, white on top. An app store
          listing is the one page where the item's identity should own the
          chrome: there is exactly one app here, so the colour reads as its
          brand rather than as decoration (which is why cards get a small tile
          instead). Sticky, so Install stays reachable down the page. */}
      {/* HEADER — the full width of the page, because it is the page's
          subject. Nested in the content column (where it briefly lived) it had
          to share the row with the rail, which squeezed Install into a gap. */}
      <div className="border-b border-outline-variant/70">
        <div className="mx-auto flex w-full max-w-6xl flex-col gap-4 px-6 py-6">
          <AppOverviewHeader
            app={overviewApp}
            mode="view"
            action={
              <div className="flex flex-wrap items-center gap-2">
                <GalleryPreviewButton appId={appId} />
                <Button onClick={install} disabled={usable.length === 0}>
                  Install {name}
                </Button>
              </div>
            }
            note="Your own copy. Nothing runs until you connect accounts."
          />
        </div>
      </div>

      <div className="mx-auto grid w-full max-w-6xl gap-6 px-6 py-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <div className="flex min-w-0 flex-col gap-5">
          {/* NOTHING is installable: say so, rather than rendering an empty
              page beside a disabled button. A copy is made from a part's LIVE
              version, so an app listed while its parts are still drafts has
              nothing to copy — and this page used to show a blank body, which
              reads as "the sections are missing" rather than "this app is not
              ready". */}
          {usable.length === 0 ? (
            <EmptyState
              boxed
              icon={TriangleAlert}
              title={`${name} isn't ready to install yet`}
              hint={
                broken.length === 1
                  ? `Its part “${broken[0].name}” has never been switched on, so there is no live version to copy. The person who listed it needs to publish it first.`
                  : `None of its ${broken.length} parts has been switched on, so there is no live version to copy. The person who listed it needs to publish them first.`
              }
            />
          ) : (
            /* The parts, drawn by the same component the wizard's last step
               uses — so a section cannot look like two different things
               depending on which screen you reached it from. */
            <AppOverviewParts app={overviewApp} mode="view" />
          )}



        </div>

        {/* STICKY RAIL — the most-copied detail across Slack, Shopify,
            Atlassian and VS Code: the install action stays reachable however
            far you scroll through the preview. */}
        {/* ONE panel with ruled sections rather than three floating cards —
            three cards read as three unrelated widgets; a panel reads as the
            listing's fact sheet. Sticky, because Install must stay reachable
            however far you scroll the preview (Slack, Shopify, Atlassian and
            VS Code all do this). */}
        <aside className="lg:sticky lg:top-20 lg:self-start">
          <div className="card-raised divide-y divide-outline-variant/70 overflow-hidden rounded-xl border border-outline-variant bg-card">
            {/* The question people actually have before installing — Slack
                puts "this app will be able to…" in exactly this slot. */}
            {connectors.length > 0 ? (
              <div className="flex flex-col gap-2.5 p-4">
                <span className="ui-label">Accounts it uses</span>
                {/* Provider AND what it is used for. A bare logo answers "does
                    this touch my accounting system?" but not "to do what?" —
                    which is the question anyone weighing handing over GST portal
                    credentials actually has. The plan already carries it. */}
                <ul className="flex flex-col gap-2.5">
                  {connectors.map((entry) => (
                    <li key={entry.provider} className="flex items-start gap-2.5">
                      <span className="mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-lg border border-outline-variant bg-surface-container">
                        <ConnectorIcon connector={entry.provider} size={14} />
                      </span>
                      <span className="flex min-w-0 flex-col">
                        <span className="truncate text-xs font-medium capitalize text-on-surface">
                          {entry.provider}
                        </span>
                        <span className="line-clamp-2 text-xs leading-relaxed text-on-surface-variant">
                          {entry.uses.join(" · ")}
                        </span>
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}


            <div className="flex flex-col gap-3 p-4">
              <span className="ui-label">How it works</span>
              <ol className="flex flex-col gap-3">
                {HOW_IT_WORKS.map((step, index) => (
                  <li key={step.title} className="flex items-start gap-2.5">
                    {/* Number on the SIDE, not above — it keeps each step to two
                        lines in a narrow rail and lines the sequence up
                        vertically so you can scan 1-2-3-4 down the edge. */}
                    <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full bg-surface-container text-[10px] font-semibold text-on-surface-variant">
                      {index + 1}
                    </span>
                    <span className="flex min-w-0 flex-col gap-0.5">
                      <span className="text-xs font-medium text-on-surface">{step.title}</span>
                      <span className="text-xs leading-relaxed text-on-surface-variant">
                        {step.body}
                      </span>
                    </span>
                  </li>
                ))}
              </ol>
            </div>

            <div className="flex flex-col gap-2 p-4">
              <div className="flex items-center gap-2">
                <span className="ui-label">What&apos;s included</span>
                <span className="ui-label ml-auto">
                  {totals.workflows} {totals.workflows === 1 ? "workflow" : "workflows"}
                </span>
              </div>
              <ul className="flex flex-col gap-1.5 text-xs text-on-surface-variant">
                {usable.map((row) => (
                  <li key={row.section_id} className="flex items-center gap-2">
                    <span className="size-1.5 shrink-0 rounded-full bg-emerald-500" />
                    <span className="truncate">{row.name}</span>
                  </li>
                ))}
                {broken.map((row) => (
                  <li key={row.section_id} className="flex items-center gap-2">
                    <span className="size-1.5 shrink-0 rounded-full bg-on-surface-variant/30" />
                    <span className="truncate line-through opacity-60">{row.name}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </aside>
      </div>
    </div>
  )
}
