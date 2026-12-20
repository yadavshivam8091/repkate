"use client"

import { Clock3 } from "lucide-react"

import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog"
import { cn } from "@/lib/utils"

/**
 * "How would you like to start?" — the shape of every first-fork question in the
 * product.
 *
 * One component because there is one question: a title, and two to four cards
 * that each show a picture of the OUTCOME rather than an icon, so you choose by
 * recognising the thing you want before you read a word. Workflows and apps each
 * had their own copy of this, and they had drifted — different radius, padding,
 * hover colour and art aspect — so the two dialogs reachable from the same Create
 * menu looked like two products.
 *
 * The scrim does NOT blur. This is a question with a few answers, not a takeover,
 * and the page behind it is useful context; dimming says "answer this first"
 * without pretending the app went away.
 *
 * Art is drawn in our own components rather than shipped as images — it stays
 * correct in both themes, weighs nothing, and can show the actual UI instead of a
 * stock illustration.
 */
export function ChooserDialog({
  open,
  onOpenChange,
  icon: Icon,
  title,
  children,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  icon: React.ElementType
  title: string
  children: React.ReactNode
}) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        className="max-w-[calc(100%-2rem)] gap-0 rounded-2xl p-5 sm:max-w-3xl sm:p-6"
        overlayClassName="bg-black/25 supports-backdrop-filter:backdrop-blur-none"
      >
        <div className="mb-4 flex items-center gap-2.5 pr-8">
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
            <Icon className="size-4" />
          </span>
          <DialogTitle className="text-base font-semibold text-on-surface">{title}</DialogTitle>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">{children}</div>
      </DialogContent>
    </Dialog>
  )
}

export function ChooserCard({
  title,
  body,
  art,
  onSelect,
  soon,
}: {
  title: string
  body: string
  art: React.ReactNode
  onSelect?: () => void
  /** Shown, and not clickable. Hiding it would make it a surprise later. */
  soon?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      disabled={soon}
      className={cn(
        "group flex flex-col gap-2.5 rounded-xl border border-outline-variant bg-card p-3 text-left",
        "transition-[box-shadow,border-color] duration-200",
        soon
          ? "cursor-default"
          : "hover:border-primary hover:shadow-[0_2px_4px_rgb(0_0_0/.04),0_8px_20px_-8px_rgb(0_0_0/.10)] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary",
      )}
    >
      {/* A band, not a panel: at 4/3 four frames made a dialog you had to scroll,
          and a card whose picture is bigger than its own explanation is
          decoration. 10/3 is enough to recognise the thing, not enough to
          dominate the card. */}
      <div className="relative flex aspect-[10/3] items-center justify-center overflow-hidden rounded-xl bg-primary/[0.06] p-2.5">
        {/* The DIMMING is on the art, not the frame — dimming the frame took the
            badge down with it, which is why it was hard to read. */}
        <span className={cn("flex w-full items-center justify-center", soon && "opacity-40")}>
          {art}
        </span>
        {/* On the art, not beside the title: it qualifies the whole card, and up
            here it is read before you invest in the description. */}
        {soon ? (
          <span className="absolute right-2 top-2 flex items-center gap-1 rounded-md bg-primary px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-primary-foreground shadow-sm">
            <Clock3 className="size-2.5" />
            Coming soon
          </span>
        ) : null}
      </div>
      <div className="flex flex-col gap-0.5">
        <span className="text-sm font-semibold text-on-surface">{title}</span>
        <span className="text-xs leading-relaxed text-on-surface-variant">{body}</span>
      </div>
    </button>
  )
}
