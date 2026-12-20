"use client"

import { useEffect, useRef } from "react"

/**
 * Generic scroll-triggered "load more" sentinel — attach `sentinelRef` to a
 * marker element at the end of a list; `onLoadMore` fires once when it enters
 * the viewport. Not specific to runs so any future infinite list can reuse it.
 */
export function useInfiniteScrollSentinel({
  onLoadMore,
  canLoadMore,
  rootMargin = "200px",
}: {
  onLoadMore: () => void
  canLoadMore: boolean
  rootMargin?: string
}) {
  const sentinelRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    const node = sentinelRef.current
    if (!node || !canLoadMore) return

    const observer = new IntersectionObserver(
      (entries) => {
        if (entries[0]?.isIntersecting) onLoadMore()
      },
      { root: null, rootMargin, threshold: 0 },
    )
    observer.observe(node)
    return () => observer.disconnect()
  }, [canLoadMore, onLoadMore, rootMargin])

  return sentinelRef
}
