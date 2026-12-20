"use client"

import { useQuery } from "@tanstack/react-query"

import { getWorkflowDraft } from "@/features/workflow/api/build-session"

/** Query a workflow's saved draft JSON. Disabled until the session is bound to a
 *  workflow (`workflowId` null on a fresh, not-yet-composed chat). */
export function useWorkflowDraft(workflowId: string | null, versionId?: string | null) {
  return useQuery({
    // `versionId` is part of the key so a newly authored draft is refetched
    // instead of served from the previous version's cache entry.
    queryKey: ["workflow-draft", workflowId, versionId ?? null],
    queryFn: () => getWorkflowDraft(workflowId as string),
    enabled: !!workflowId,
    staleTime: 0,
    refetchOnMount: "always",
  })
}
