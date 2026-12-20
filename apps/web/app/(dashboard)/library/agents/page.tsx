"use client"

import Link from "next/link"
import { Bot, Waypoints } from "lucide-react"

import { Button } from "@/components/ui/button"
import { BuildYourOwnButton, Library } from "@/features/library"

/**
 * The agents shelf, which is empty — and says so rather than pretending.
 *
 * The tab exists because agents are a real part of the plan and hiding the shelf
 * would make them a surprise later. There is nothing behind it yet: no table, no
 * endpoint, nothing to list. A grid of "coming soon" cards would be a lie with a
 * layout; a sentence explaining the difference is useful either way.
 */
export default function LibraryAgentsPage() {
  return (
    <Library tab="agents" searchPlaceholder="Search agents…" action={<BuildYourOwnButton />}>
      <div className="flex flex-col items-center gap-3 rounded-xl border border-dashed border-outline-variant px-6 py-16 text-center">
        <span className="flex size-11 items-center justify-center rounded-xl bg-surface-container">
          <Bot className="size-5 text-on-surface-variant" />
        </span>
        <p className="text-sm font-medium text-on-surface">Agents aren&apos;t here yet</p>
        <p className="max-w-md text-body-sm leading-relaxed text-on-surface-variant">
          A workflow runs the steps you defined. An agent decides what to do — it reads,
          judges and acts on its own, and asks you when it is unsure. Nothing to browse
          yet.
        </p>
        <Button asChild variant="outline" size="sm" className="mt-1">
          <Link href="/library/workflows">
            <Waypoints className="size-3.5" />
            Browse workflows instead
          </Link>
        </Button>
      </div>
    </Library>
  )
}
