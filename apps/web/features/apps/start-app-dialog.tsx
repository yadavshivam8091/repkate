"use client"

import { useRouter } from "next/navigation"
import { LayoutGrid, Sparkles } from "lucide-react"

import { ChooserCard, ChooserDialog } from "@/components/ui/chooser-dialog"
import { cn } from "@/lib/utils"

/**
 * The one fork in creating an app: build it, or install one that already
 * exists.
 *
 * "Build it yourself" goes to the DESCRIBE page, not the wizard — the same
 * place the workflow dialog's matching card goes. It used to open manual
 * configuration, which made two Create-menu items opened from one menu behave
 * like different products. Picking the pieces by hand is still on that page,
 * one line down.
 *
 * A popup rather than a page, because it is a question with two answers and no
 * state of its own — a route for that is chrome around one decision. It is also
 * why nothing here navigates twice: each card goes straight to its destination.
 *
 * The card and the shell come from `ChooserDialog` — the same ones the workflow
 * fork uses. They were separate copies that had drifted apart in radius, padding,
 * hover colour and art aspect, so two dialogs opened from the same Create menu
 * looked like two different products.
 */
export function StartAppDialog({
  open,
  onOpenChange,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const router = useRouter()

  const choose = (href: string) => {
    onOpenChange(false)
    router.push(href)
  }

  return (
    <ChooserDialog
      open={open}
      onOpenChange={onOpenChange}
      icon={Sparkles}
      title="How would you like to start?"
    >
      <ChooserCard
        title="Build it yourself"
        body="Describe what you want to keep track of, say it out loud, or pick the pieces by hand — all three, on one screen."
        onSelect={() => choose("/apps/start")}
        art={<BuildArt />}
      />
      <ChooserCard
        title="Start from ready-made"
        body="Install an app someone already built. You get your own copy to change."
        onSelect={() => choose("/library/apps")}
        art={<MarketplaceArt />}
      />
    </ChooserDialog>
  )
}

/** An app being assembled: its tile, and the sections stacking up under it. */
function BuildArt() {
  return (
    <div className="flex w-full max-w-[260px] items-center gap-2 rounded-lg bg-card p-2.5 shadow-[0_1px_2px_rgb(0_0_0/.05)]">
      <span className="flex size-7 shrink-0 items-center justify-center rounded-md bg-violet-500 text-[9px] font-semibold text-white">
        SD
      </span>
      {/* The app's parts, in a ROW. The band the shared card gives every art is
          10/3 — a stacked list rendered here would be clipped, and clipped art
          reads as a bug rather than as a picture. */}
      {[1, 2, 3].map((index) => (
        <div
          key={index}
          className="flex flex-1 flex-col gap-1 rounded-md border border-outline-variant px-1.5 py-1.5"
        >
          <span className="flex items-center gap-1">
            <span className="flex size-3 items-center justify-center rounded-full bg-surface-container text-[6px] text-on-surface-variant">
              {index}
            </span>
            {index === 3 ? (
              <span className="ml-auto text-[9px] text-on-surface-variant">+</span>
            ) : (
              <span className="ml-auto size-1.5 rounded-full bg-emerald-500/70" />
            )}
          </span>
          <span className="h-1 w-full rounded-full bg-on-surface/15" />
        </div>
      ))}
    </div>
  )
}

/** A shelf of finished apps, one of them being taken. */
function MarketplaceArt() {
  return (
    <div className="flex w-full max-w-[280px] items-stretch gap-1.5">
      {[
        { initials: "SR", tone: "bg-sky-500", install: true },
        { initials: "GD", tone: "bg-amber-500", install: false },
        { initials: "IN", tone: "bg-emerald-500", install: false },
        { initials: "HR", tone: "bg-rose-500", install: false },
      ].map((card) => (
        <div
          key={card.initials}
          className={cn(
            "flex flex-1 flex-col gap-1 rounded-lg bg-card p-1.5",
            card.install
              ? "shadow-[0_2px_6px_rgb(0_0_0/.10)]"
              : "opacity-60 shadow-[0_1px_2px_rgb(0_0_0/.05)]",
          )}
        >
          <span
            className={cn(
              "flex size-4.5 items-center justify-center rounded-md text-[7px] font-semibold text-white",
              card.tone,
            )}
          >
            {card.initials}
          </span>
          <span className="h-1 w-full rounded-full bg-on-surface/15" />
          {card.install ? (
            <span className="flex items-center justify-center gap-0.5 rounded-[4px] bg-primary px-1 py-0.5 text-[7px] font-medium text-primary-foreground">
              <LayoutGrid className="size-2" />
              Install
            </span>
          ) : (
            <span className="h-3 rounded-[4px] bg-surface-container" />
          )}
        </div>
      ))}
    </div>
  )
}
