"use client"

/**
 * StatusChip — THE status pill. Renders any `StatusMeta` from lib/status.ts;
 * no feature should hand-roll a status badge again.
 *
 *   <StatusChip meta={statusMeta(RUN_STATUS_META, run.status, "queued")} />
 */

import type { StatusMeta } from "@/lib/status"
import { cn } from "@/lib/utils"

export function StatusChip({
  meta,
  size = "sm",
  showIcon = true,
  className,
}: {
  meta: StatusMeta
  size?: "xs" | "sm"
  showIcon?: boolean
  className?: string
}) {
  const Icon = meta.icon
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border font-medium",
        size === "xs" ? "px-2 py-0.5 text-[10px]" : "px-2.5 py-0.5 text-xs",
        meta.chip,
        className,
      )}
    >
      {showIcon && Icon ? (
        <Icon className={cn(size === "xs" ? "size-2.5" : "size-3", meta.spin && "animate-spin")} />
      ) : null}
      {meta.label}
    </span>
  )
}

/** Solid accent dot variant (list rows, legends). */
export function StatusDot({ meta, className }: { meta: StatusMeta; className?: string }) {
  return <span className={cn("size-1.5 shrink-0 rounded-full", meta.dot, className)} />
}
