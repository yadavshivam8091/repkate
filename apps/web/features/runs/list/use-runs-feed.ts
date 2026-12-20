"use client"

import { useMemo } from "react"
import { useInfiniteQuery } from "@tanstack/react-query"

import { isTerminalRun, listAccountRuns, listWorkflowRuns, type WorkflowRunListItem } from "@/lib/api/runs"

const PAGE_SIZE = 10
const POLL_MS = 5_000

/**
 * Real cursor-based infinite scroll over the runs feed — account-wide, or
 * scoped to one workflow when `workflowId` is set (switches endpoints, not a
 * client-side filter: the account-wide route has no workflow_id param).
 */
export function useRunsFeed(workflowId: string | null) {
  const query = useInfiniteQuery({
    queryKey: ["runs-feed", workflowId ?? "all"],
    queryFn: ({ pageParam }) =>
      workflowId
        ? listWorkflowRuns(workflowId, { cursor: pageParam, limit: PAGE_SIZE })
        : listAccountRuns({ cursor: pageParam, limit: PAGE_SIZE }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.next_cursor ?? undefined,
    // A feed of "live and historical" runs that never re-fetches shows a
    // spinner on a run that finished an hour ago, and freezes its duration at
    // whatever it read on mount. Poll only while something is actually live.
    refetchInterval: (query) =>
      query.state.data?.pages.some((page) => page.items.some((run) => !isTerminalRun(run.status)))
        ? POLL_MS
        : false,
  })

  // Defensive id-based dedupe: the backend cursor is a single-column keyset
  // (plain created_at timestamp, no id tiebreaker), so a same-millisecond
  // boundary could in theory repeat a row across pages.
  const runs = useMemo(() => {
    const byId = new Map<string, WorkflowRunListItem>()
    for (const page of query.data?.pages ?? []) {
      for (const item of page.items) byId.set(item.id, item)
    }
    return Array.from(byId.values())
  }, [query.data])

  return { ...query, runs }
}
