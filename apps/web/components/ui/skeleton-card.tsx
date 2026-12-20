"use client"

/**
 * The shared loading placeholders — stat tile, list card, template card, detail
 * preview. Replaces four per-page skeleton components, and now a fifth: a
 * `CardSkeletons` that drew plain height-only boxes because whoever added it
 * (me) did not look here first.
 */

import { Card } from "@/components/ui/card"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

export function SkeletonCard({
  variant = "card",
  rows = 3,
  className,
}: {
  variant?: "stat" | "card" | "template" | "detail"
  rows?: number
  className?: string
}) {
  if (variant === "stat") {
    return (
      <Card className={cn("flex flex-col gap-2 p-4", className)}>
        <Skeleton className="size-8 rounded-lg" />
        <Skeleton className="h-6 w-16" />
        <Skeleton className="h-3 w-24" />
      </Card>
    )
  }
  if (variant === "template") {
    return (
      <Card className={cn("flex flex-col gap-3 p-4", className)}>
        <Skeleton className="size-10 rounded-xl" />
        <Skeleton className="h-4 w-3/4" />
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-3 w-2/3" />
      </Card>
    )
  }
  if (variant === "detail") {
    return (
      <Card className={cn("flex flex-col gap-4 p-6", className)}>
        <Skeleton className="h-6 w-1/3" />
        <div className="grid grid-cols-3 gap-4">
          {Array.from({ length: 6 }).map((_, i) => (
            <div key={i} className="flex flex-col gap-1.5">
              <Skeleton className="h-3 w-16" />
              <Skeleton className="h-4 w-24" />
            </div>
          ))}
        </div>
      </Card>
    )
  }
  return (
    <Card className={cn("flex flex-col gap-3 p-4", className)}>
      {Array.from({ length: rows }).map((_, i) => (
        <div key={i} className="flex items-center gap-3">
          <Skeleton className="size-8 rounded-lg" />
          <div className="flex flex-1 flex-col gap-1.5">
            <Skeleton className="h-3.5 w-2/5" />
            <Skeleton className="h-3 w-3/5" />
          </div>
        </div>
      ))}
    </Card>
  )
}

/**
 * A grid's worth of placeholders.
 *
 * `height` matters and is why it is a prop: a placeholder shorter than the real
 * card makes the page jump when the data lands, and four shelves each guessed
 * their own (104px, 164px, 168px, 236px for cards that are 236px tall).
 */
export function CardSkeletons({
  count,
  height,
  variant = "template",
  className,
}: {
  count: number
  /** Tailwind height of ONE card, e.g. `h-[236px]`. Match the real card. */
  height: string
  variant?: "stat" | "card" | "template" | "detail"
  className?: string
}) {
  return (
    <>
      {Array.from({ length: count }).map((_, index) => (
        <SkeletonCard key={index} variant={variant} className={cn(height, className)} />
      ))}
    </>
  )
}
