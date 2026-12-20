"use client"

import { useInfiniteQuery, useQuery } from "@tanstack/react-query"

import { getIntegrations, getIntegrationsPage } from "@/lib/api/integrations"

/** The full curated set in one request — for surfaces that render everything
 *  (dialogs, pickers) rather than an infinite list. */
export function useIntegrations() {
  return useQuery({
    queryKey: ["integrations"],
    queryFn: getIntegrations,
    staleTime: 60_000,
  })
}

/**
 * Paged connectors for the infinite list.
 *
 * `search` is part of the query key, so typing starts a fresh pagination rather
 * than appending filtered pages onto unfiltered ones — the bug you get for free
 * when the key ignores the filter.
 */
export function useIntegrationsInfinite(search: string, limit = 40) {
  const query = useInfiniteQuery({
    queryKey: ["integrations", "infinite", search, limit],
    queryFn: ({ pageParam }) => getIntegrationsPage({ cursor: pageParam, search, limit }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.nextCursor,
    staleTime: 60_000,
  })

  // Server order is preserved, never re-sorted here. The server ranks the WHOLE
  // filtered set before paging, so re-sorting only the pages fetched so far
  // could disagree with it at a page boundary — which is exactly how the tiers
  // came out wrong before.
  const items = (query.data?.pages ?? []).flatMap((page) => page.items)

  return { ...query, items }
}
