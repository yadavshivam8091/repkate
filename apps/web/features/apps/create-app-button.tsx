"use client"

import Link from "next/link"
import { Plus } from "lucide-react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

/**
 * Every "new app" entry point, so the front door is decided once in one place.
 *
 * It goes to `/apps/start` — the describe-it page — not to a chooser popup:
 * the page itself carries the other ways in (the ready-made shelf, and the
 * wizard as a footnote), so a dialog asking "how?" before the page could was
 * a question asked twice.
 */
export function CreateAppButton({
  label = "New app",
  variant,
  className,
}: {
  label?: string
  variant?: "default" | "outline"
  /** Layout only (width, margin). The SIZE is fixed at the default 32px —
   *  page chrome, not a hero CTA — because letting callers pick is how the same
   *  button ended up at three heights across three pages. */
  className?: string
}) {
  return (
    <Button asChild variant={variant} className={className}>
      <Link href="/apps/start">
        <Plus />
        {label}
      </Link>
    </Button>
  )
}

/** The dashed tile at the end of the apps row — same door, different shape. */
export function CreateAppTile({ className }: { className?: string }) {
  return (
    <Link
      href="/apps/start"
      className={cn(
        "flex flex-col items-center justify-center gap-1.5 rounded-xl border border-dashed border-outline-variant p-3.5 text-on-surface-variant transition-colors hover:border-outline hover:text-on-surface",
        className,
      )}
    >
      <Plus className="size-4" />
      <span className="text-xs font-medium">New app</span>
    </Link>
  )
}
