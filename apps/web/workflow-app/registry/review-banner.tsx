"use client"

import { useTransition } from "react"

import { Button } from "@/components/ui/button"
import { markReviewedAction } from "@/workflow-app/server/actions"

/**
 * Shown when something this section is built on changed, and the screen was
 * rebuilt to match. It says so in the user's terms — what they set up may now
 * behave differently — and clears only when a person says they've looked.
 * Auto-clearing would defeat the purpose.
 */
export function ReviewBanner({
  appId,
  sectionId,
  slug,
}: {
  appId: string
  sectionId: string
  slug: string
}) {
  const [pending, startTransition] = useTransition()

  return (
    <div className="flex items-center gap-3 rounded-xl border border-amber-500/30 bg-amber-500/5 px-4 py-3">
      <p className="min-w-0 flex-1 text-sm text-on-surface-variant">
        This part was updated, so what it shows may have changed. Worth a look.
      </p>
      <Button
        size="sm"
        variant="outline"
        disabled={pending}
        onClick={() =>
          startTransition(async () => {
            await markReviewedAction(appId, sectionId, slug)
          })
        }
      >
        {pending ? "…" : "Looks right"}
      </Button>
    </div>
  )
}
