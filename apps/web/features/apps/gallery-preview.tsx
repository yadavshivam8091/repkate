"use client"

/**
 * A public app shown AS IT WOULD LOOK, above the install action.
 *
 * EMBEDDED, not re-implemented. The renderer lives on the app surface and the
 * platform never imports it — that boundary is enforced by lint
 * (no-restricted-imports), and for good reason: an app can move to its own
 * origin, and a platform-side copy of the renderer would drift from the real
 * one the moment a new spec archetype landed. A first attempt hand-rolled a
 * mini table here and did exactly that: anything it did not recognise rendered
 * as a generic grid.
 *
 * So this frames `/workflowapp/preview/{id}`, which renders the SAME
 * `SectionBody` an installed app uses. What you see is what you get, by
 * construction rather than by care.
 *
 * Rows are empty and `can_run` is false, so nothing here is anyone's real data
 * and no action can fire.
 */

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { Eye, ExternalLink } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"

import { getGalleryPreview } from "@/lib/api/apps"
import { appPreviewUrl } from "@/lib/app-urls"

/**
 * The preview payload, shared with the listing.
 *
 * The listing needs the app's description and each section's authored detail
 * (stage labels, column names) — all of which live on this endpoint and nowhere
 * else the install page already calls. Exposed as a hook so the two components
 * share ONE request rather than fetching the same payload twice.
 */
export function useGalleryPreview(appId: string) {
  return useQuery({
    queryKey: ["apps", "gallery", appId, "preview"],
    queryFn: () => getGalleryPreview(appId),
    staleTime: 5 * 60_000,
  })
}

/** Stage labels a section will track, e.g. Pending → Filed → Acknowledged. */
export function stagesOf(section: { stage_tiles: Array<{ label: string }> }): string[] {
  return section.stage_tiles.map((tile) => tile.label).filter(Boolean)
}

/** Column headings of a section's screen, from its authored spec.
 *
 *  `spec.collection.columns[].label` — checked against a live spec rather than
 *  guessed. A first version read `spec.data.fields`, which is empty on every
 *  real section: `data` holds the action payload, `collection` holds the table.
 *
 *  Read defensively: the spec is authored JSON whose shape has already moved
 *  once (stage labels migrated to the transformer), and a listing that throws
 *  on an unexpected key would take the install page with it. */
export function columnsOf(spec: Record<string, unknown>): string[] {
  const collection = spec.collection
  if (!collection || typeof collection !== "object") return []
  const columns = (collection as Record<string, unknown>).columns
  if (!Array.isArray(columns)) return []
  return columns
    .map((column) =>
      column && typeof column === "object"
        ? String(
            (column as Record<string, unknown>).label ??
              (column as Record<string, unknown>).name ??
              "",
          )
        : "",
    )
    .filter(Boolean)
}

/**
 * The button, and the preview behind it.
 *
 * Inline, the iframe took the height of a screen from a page whose job is to
 * describe an app — and it loaded for everyone, including the people who had
 * already decided. Behind a button it costs nothing until asked for, and it
 * gets the whole dialog when it is.
 */
export function GalleryPreviewButton({ appId }: { appId: string }) {
  const [open, setOpen] = useState(false)

  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        <Eye />
        Preview app
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent
          className="max-w-[calc(100%-2rem)] gap-3 p-4 sm:max-w-5xl"
          overlayClassName="supports-backdrop-filter:backdrop-blur-none"
        >
          <DialogTitle className="text-title-md text-on-surface">
            What your team will see
          </DialogTitle>
          <GalleryPreview appId={appId} />
        </DialogContent>
      </Dialog>
    </>
  )
}

function GalleryPreview({ appId }: { appId: string }) {
  const [failed, setFailed] = useState(false)
  const src = appPreviewUrl(appId)

  // A preview is a nicety — its absence must never block installing.
  if (failed) return null

  return (
    <section className="overflow-hidden rounded-xl border border-outline-variant bg-card">
      {/* A window chrome bar — the ONE place dark belongs on this page. It turns
          a live embed into a recognisable artifact rather than a broken region
          of the page, which is what Dribbble shots, Webflow template previews
          and Vercel demos all rely on. Inverted in dark mode: a dark bar on a
          dark page stops reading as a frame at all. */}
      <header className="flex items-center gap-2 bg-[#2c2c2e] px-3 py-2 dark:bg-[#e8e8ea]">
        <span className="flex gap-1.5" aria-hidden>
          <span className="size-2.5 rounded-full bg-white/25 dark:bg-black/20" />
          <span className="size-2.5 rounded-full bg-white/25 dark:bg-black/20" />
          <span className="size-2.5 rounded-full bg-white/25 dark:bg-black/20" />
        </span>
        <span className="mx-auto flex items-center gap-1.5 text-xs text-white/70 dark:text-black/60">
          <Eye className="size-3" />
          Preview — no data until it runs
        </span>
        <a
          href={src}
          target="_blank"
          rel="noreferrer"
          className="inline-flex items-center gap-1 text-xs text-white/70 transition-colors hover:text-white dark:text-black/60 dark:hover:text-black"
        >
          Full size
          <ExternalLink className="size-3" />
        </a>
      </header>

      {/* Fixed height with its own scroll: a ten-section app would otherwise
          push the install action off the page, and that action is why you came. */}
      <iframe
        src={src}
        title="App preview"
        // Same-origin today; `sandbox` keeps it inert either way — it renders
        // read-only content and needs neither forms nor top-level navigation.
        sandbox="allow-same-origin"
        loading="lazy"
        onError={() => setFailed(true)}
        className="h-[460px] w-full border-0 bg-background"
      />
    </section>
  )
}
