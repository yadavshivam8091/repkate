"use client"

/**
 * Generic page/section async states — replaces per-page loading/error ternary
 * chains (the audit found seven).
 *
 *   if (loading) return <PageLoading />
 *   if (error)   return <PageError message="Could not load this run." backHref="/runs" backLabel="Back to runs" />
 *   <QueryState isLoading={q.isLoading} isError={q.isError} data={items} empty={<EmptyState …/>}>
 *     {(items) => <List items={items} />}
 *   </QueryState>
 */

import { Loader2, XCircle, type LucideIcon } from "lucide-react"
import Link from "next/link"
import type { ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

export function PageLoading({ className = "h-full" }: { className?: string }) {
  return (
    <div className={`flex items-center justify-center ${className}`}>
      <Loader2 className="size-5 animate-spin text-muted-foreground" />
    </div>
  )
}

export function PageError({
  message,
  backHref,
  backLabel = "Go back",
  onRetry,
  className = "h-full",
}: {
  message: string
  backHref?: string
  backLabel?: string
  onRetry?: () => void
  className?: string
}) {
  return (
    <div className={`flex flex-col items-center justify-center gap-2 text-center ${className}`}>
      <XCircle className="size-8 text-muted-foreground/50" />
      <p className="text-sm font-medium text-on-surface">{message}</p>
      {backHref ? (
        <Button variant="outline" asChild className="mt-2">
          <Link href={backHref}>{backLabel}</Link>
        </Button>
      ) : null}
      {onRetry ? (
        <Button variant="outline" className="mt-2" onClick={onRetry}>
          Try again
        </Button>
      ) : null}
    </div>
  )
}

export function EmptyState({
  icon: Icon,
  title,
  hint,
  action,
  boxed = false,
  className = "",
}: {
  icon?: LucideIcon
  title: string
  hint?: string
  action?: ReactNode
  /**
   * Draw the dashed frame — for an empty state that stands in for a GRID or a
   * list, where the frame says "the thing that goes here is missing". Inside a
   * panel that already has its own border, leave it off.
   *
   * A prop rather than a second component: nine of these were hand-rolled around
   * the product and had drifted (rounded-xl beside rounded-2xl, a size-10 square
   * tile beside a size-12 circle, py-10 beside py-12), which on the same page
   * reads as unfinished rather than as variety.
   */
  boxed?: boolean
  className?: string
}) {
  return (
    <div
      className={cn(
        "flex flex-col items-center justify-center gap-1.5 p-8 text-center",
        boxed &&
          "rounded-xl border border-dashed border-outline-variant bg-surface-container-lowest px-6 py-12",
        className,
      )}
    >
      {Icon ? (
        boxed ? (
          <span className="mb-1 flex size-10 items-center justify-center rounded-lg bg-surface-container">
            <Icon className="size-4.5 text-on-surface-variant" />
          </span>
        ) : (
          <Icon className="mb-1 size-7 text-muted-foreground/40" />
        )
      ) : null}
      <p className="text-sm font-medium text-on-surface">{title}</p>
      {hint ? (
        <p className={cn("text-xs text-muted-foreground", boxed && "max-w-sm text-body-sm")}>
          {hint}
        </p>
      ) : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  )
}

/** Render-prop wrapper collapsing the isLoading/isError/empty ternary chain. */
export function QueryState<T>({
  isLoading,
  isError,
  data,
  loading,
  error,
  empty,
  isEmpty,
  children,
}: {
  isLoading: boolean
  isError: boolean
  data: T | null | undefined
  loading?: ReactNode
  error?: ReactNode
  empty?: ReactNode
  /** Custom emptiness test (default: null/undefined or empty array). */
  isEmpty?: (data: T) => boolean
  children: (data: T) => ReactNode
}) {
  if (isLoading) return <>{loading ?? <PageLoading className="min-h-32" />}</>
  if (isError) return <>{error ?? <PageError message="Something went wrong." className="min-h-32" />}</>
  if (
    data == null ||
    (isEmpty ? isEmpty(data) : Array.isArray(data) && data.length === 0)
  ) {
    return <>{empty ?? null}</>
  }
  return <>{children(data)}</>
}
