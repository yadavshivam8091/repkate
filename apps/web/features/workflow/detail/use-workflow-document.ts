"use client"

import { useQuery } from "@tanstack/react-query"

import { getVersionJson } from "@/lib/api/workflows"
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"

/**
 * The workflow's live document, for the read-only canvas.
 *
 * Replaces an earlier `useWorkflowSteps` that flattened the same JSON into a
 * numbered list — which was a lie for any workflow containing a condition,
 * since a branch has no honest linear order. The canvas already draws
 * branches, so the raw document is what it wants.
 *
 * Prefers the ACTIVE version: the detail page shows what is running, not what
 * is being edited. Falls back to the draft so a never-published workflow still
 * renders something.
 */
export function useWorkflowDocument(workflowId: string, versionId: string | null) {
  return useQuery({
    queryKey: ["workflow-document", workflowId, versionId],
    enabled: Boolean(versionId),
    queryFn: () => getVersionJson(workflowId, versionId as string),
    select: (document) => document as unknown as WorkflowJson,
  })
}
