"use client"

import { useQuery } from "@tanstack/react-query"

import { getRunStats } from "@/lib/api/dashboard"

/** Account-wide run stats for the feed's header cards — independent of
 *  whatever page of the feed is currently loaded, so it never shrinks as the
 *  user scrolls. */
export function useRunStats() {
  return useQuery({
    queryKey: ["run-stats"],
    queryFn: getRunStats,
    staleTime: 60_000,
  })
}
