"use client"

/**
 * LiveIndicator — the shared "is this page's stream up?" chip.
 *
 * Pair it with any `useEventStream`-family hook:
 *
 *   const { connected } = useRunEventStream({ streamPath, onEvent })
 *   <LiveIndicator connected={connected} />
 *
 * `idle` renders nothing (stream intentionally off, e.g. terminal run).
 */

import { cn } from "@/lib/utils"

export interface LiveIndicatorProps {
  connected: boolean
  /** True when the stream is deliberately not running (hides the chip). */
  idle?: boolean
  className?: string
}

export function LiveIndicator({ connected, idle = false, className }: LiveIndicatorProps) {
  if (idle) return null
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium",
        connected
          ? "border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
          : "border-amber-500/20 bg-amber-500/10 text-amber-600 dark:text-amber-400",
        className,
      )}
      role="status"
    >
      <span
        className={cn(
          "size-1.5 rounded-full",
          connected ? "animate-pulse bg-emerald-500" : "bg-amber-500",
        )}
      />
      {connected ? "Live" : "Reconnecting…"}
    </span>
  )
}
