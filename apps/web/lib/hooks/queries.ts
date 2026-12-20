"use client"

/**
 * Shared react-query resource hooks — the replacement for hand-rolled
 * `useEffect` + cancelled-flag + setLoading/setError fetching (the audit found
 * 8 copies while the QueryClientProvider was already wired app-wide).
 *
 * Conventions: queryKey = [resource, id?, params?]; hooks disable themselves on
 * null ids. Feature-local data can use `useQuery` directly — but repeated
 * resources belong here.
 */

import { useInfiniteQuery, useQuery } from "@tanstack/react-query"

import { listApps, listAppInbox, listGallery } from "@/lib/api/apps"
import {
  listWorkflowRuns,
  type ListRunsParams,
} from "@/lib/api/runs"
import { listTemplates, type ListTemplatesParams } from "@/lib/api/templates"
import { getCurrentUser } from "@/lib/api/user-management"
import {
  getReadiness,
  getWorkflow,
  listWorkflows,
  type ListWorkflowsParams,
} from "@/lib/api/workflows"

/**
 * The account's workflows, page by page, following the API's keyset cursor.
 *
 * The library view previously used `useWorkflows({ limit: 100 })` with a
 * client-side "show more", which silently capped the page at 100 rows —
 * workflow 101 was unreachable and the footer count was wrong. `next_cursor`
 * is the endpoint's own contract; this follows it.
 */
export function useInfiniteWorkflows(params: Omit<ListWorkflowsParams, "cursor"> = {}) {
  return useInfiniteQuery({
    queryKey: ["workflows", "infinite", params],
    queryFn: ({ pageParam }) =>
      listWorkflows({ ...params, cursor: pageParam ?? undefined }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  })
}

export function useWorkflows(params: ListWorkflowsParams = {}) {
  return useQuery({
    queryKey: ["workflows", params],
    queryFn: () => listWorkflows(params),
  })
}

export function useWorkflow(workflowId: string | null) {
  return useQuery({
    queryKey: ["workflow", workflowId],
    queryFn: () => getWorkflow(workflowId as string),
    enabled: !!workflowId,
  })
}

/** The key every readiness reader shares. Under `["workflows"]` on purpose: an
 *  authoring write invalidates that prefix, so readiness refreshes with the
 *  document instead of going stale beside it. */
export const readinessKey = (workflowId: string | null) =>
  ["workflows", workflowId, "readiness"] as const

export function useWorkflowReadiness(workflowId: string | null) {
  return useQuery({
    queryKey: readinessKey(workflowId),
    queryFn: () => getReadiness(workflowId as string),
    enabled: !!workflowId,
  })
}

export function useWorkflowRuns(
  workflowId: string | null,
  params: ListRunsParams = {},
) {
  return useQuery({
    queryKey: ["workflow-runs", workflowId, params],
    queryFn: () => listWorkflowRuns(workflowId as string, params),
    enabled: !!workflowId,
  })
}

// ─── Account ────────────────────────────────────────────────────────────────

/**
 * The signed-in user. ONE key, because three was a bug.
 *
 * `/auth/me` was fetched under `["auth","me"]`, `["user-management","me"]` and
 * `["me"]` by six components. React Query prefix-matches on invalidation, so
 * those three are separate caches with no common prefix: saving your profile
 * invalidated one of them and left the other two serving the old name until a
 * reload. It also meant three requests for one answer on any page that mixed
 * them.
 */
export function useMe() {
  return useQuery({
    queryKey: ME_KEY,
    queryFn: getCurrentUser,
    // Identity changes when the user edits it, and the edit invalidates this.
    staleTime: 5 * 60_000,
  })
}

/** Invalidate after anything that changes the user or their account. */
export const ME_KEY = ["auth", "me"] as const

// ─── Apps ───────────────────────────────────────────────────────────────────

/** The account's apps. `["apps"]` — the prefix every app mutation invalidates. */
export function useApps() {
  return useQuery({ queryKey: ["apps"], queryFn: listApps, staleTime: 30_000 })
}

/** What one app is waiting on a person for.
 *
 *  Polls: an item can appear because a run parked seconds ago, and a stale
 *  "nothing waiting" is the one wrong answer this list can give. */
export function useAppInbox(appId: string | null) {
  return useQuery({
    queryKey: ["apps", appId, "inbox"],
    queryFn: () => listAppInbox(appId as string),
    enabled: Boolean(appId),
    staleTime: 10_000,
    refetchInterval: 30_000,
  })
}

/** Apps published to the marketplace — a different list from `useApps`. */
export function useGallery() {
  return useQuery({ queryKey: ["apps", "gallery"], queryFn: listGallery, staleTime: 30_000 })
}

// ─── Templates ──────────────────────────────────────────────────────────────

/**
 * The template catalogue. Keyed on the PARAMS, so a shelf asking for three
 * featured rows and a picker asking for a hundred are different entries — and
 * two callers asking the same question share one request.
 *
 * Six components used to ask for `{ limit: 100 }` under a hand-written
 * `["templates","for-app"]`; that key is gone.
 */
export function useTemplates(params: ListTemplatesParams = {}) {
  return useQuery({
    queryKey: ["templates", params],
    queryFn: () => listTemplates(params),
    staleTime: 5 * 60_000,
  })
}
