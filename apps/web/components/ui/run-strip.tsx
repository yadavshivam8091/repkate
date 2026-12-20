"use client"

import Link from "next/link"

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import type { WorkflowRunListItem } from "@/lib/api/runs"
import { relativeTime } from "@/lib/format"
import { cn } from "@/lib/utils"

/**
 * The last N runs as one tick per run — oldest left, newest right.
 *
 * A five-row list tells you about five runs. This tells you about thirty in
 * the same vertical space, and answers the question a list cannot: *is this
 * normally fine, or has it been flaky all week?* One red tick among thirty
 * green reads as a blip; a red cluster reads as a regression, and the two look
 * completely different here while looking identical in a paginated table.
 *
 * Free to render: it uses the runs the caller already fetched.
 */

const TICK_TONE: Record<string, string> = {
  completed: "bg-emerald-500",
  failed: "bg-rose-500",
  cancelled: "bg-on-surface-variant/40",
  waiting_approval: "bg-amber-500",
  running: "bg-blue-500",
  queued: "bg-on-surface-variant/30",
  skipped: "bg-on-surface-variant/25",
}

const TICK_LABEL: Record<string, string> = {
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
  waiting_approval: "Waiting for approval",
  running: "Running",
  queued: "Queued",
  skipped: "Skipped",
}

export function RunStrip({
  runs,
  limit = 30,
  className,
  hoveredRunId = null,
  onHoverRun,
}: {
  runs: WorkflowRunListItem[]
  limit?: number
  className?: string
  /** The run the feed below is pointing at, if any — its tick rises out of the
   *  strip so you can see WHERE in the week you are standing. */
  hoveredRunId?: string | null
  onHoverRun?: (runId: string | null) => void
}) {
  // `runs` arrives newest-first; a timeline reads left-to-right oldest-first,
  // so the newest tick sits at the right edge where the eye lands last.
  const ticks = runs.slice(0, limit).reverse()
  if (ticks.length === 0) return null

  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      {/* Ticks CENTRED on one middle line, which is what lets the marked one
          open up AND down rather than climb off a baseline. The row is 44px to
          a 36px candle: at 20% it grows to 43.2px, so the slack has to cover
          that overhang or it would push past the sticky bar's border. */}
      <div className="flex h-11 items-center gap-[4px]">
        {ticks.map((run) => {
          const marked = run.id === hoveredRunId
          return (
          <Tooltip key={run.id}>
            <TooltipTrigger asChild>
              <Link
                href={`/runs/${run.id}`}
                aria-label={`${TICK_LABEL[run.status] ?? run.status} — ${relativeTime(
                  run.ended_at ?? run.created_at,
                )}`}
                // Pointing at a tick marks the matching card in the feed, so a
                // red tick can be traced back to what failed without clicking.
                onMouseEnter={() => onHoverRun?.(run.id)}
                onMouseLeave={() => onHoverRun?.(null)}
                // Keyboard parity: the ticks are links, so tabbing through them
                // must light the same card that pointing at them does.
                onFocus={() => onHoverRun?.(run.id)}
                onBlur={() => onHoverRun?.(null)}
                className={cn(
                  // Height is NOT data. It stays fixed across runs — duration
                  // is not the story here, outcome is, and varying heights
                  // would imply a magnitude that means nothing.
                  //
                  // 36px at rest. The hovered one is 20% taller — a SCALE, not a
                  // height, which is what makes it exactly 20% and grows it
                  // equally up and down off its own centre. A transform also
                  // never reflows the row and composites on the GPU, so thirty
                  // of these stay smooth. A run the strip does not hold simply
                  // matches nothing, so nothing scales.
                  // 8px wide, and the width NEVER changes: a marked tick that
                  // widened would shove all thirty siblings sideways.
                  "w-[8px] shrink-0 rounded-full",
                  // Transform ONLY, never `all`: the colour is the data here and
                  // must never animate. Plain ease-out, no overshoot.
                  "origin-center transition-transform duration-150 ease-out",
                  // Reduced motion: nothing moves at all. Thirty candles
                  // nudging under a pointer is precisely the incidental
                  // animation that setting exists to switch off.
                  "motion-reduce:transition-none",
                  "h-9",
                  marked && "scale-y-[1.2] motion-reduce:scale-y-100",
                  // Full status colour on EVERY candle, always. Nothing dims:
                  // the red/green shape of the week is the whole point of the
                  // strip, and fading it to mark one run destroyed the thing
                  // you came here to read.
                  TICK_TONE[run.status] ?? TICK_TONE.queued,
                )}
              />
            </TooltipTrigger>
            <TooltipContent>
              {TICK_LABEL[run.status] ?? run.status} ·{" "}
              {relativeTime(run.ended_at ?? run.created_at)}
            </TooltipContent>
          </Tooltip>
          )
        })}
      </div>
      <p className="text-xs text-on-surface-variant">
        Last {ticks.length} {ticks.length === 1 ? "run" : "runs"}
        <span className="ml-2 text-on-surface-variant/70">oldest → newest</span>
      </p>
    </div>
  )
}
