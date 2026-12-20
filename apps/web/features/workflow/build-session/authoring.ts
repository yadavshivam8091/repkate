"use client"

import { toast } from "sonner"

import {
  isAgentOperation,
  runAgentWorkflowOperations,
  runWorkflowOperations,
  type WorkflowOperation,
  type WorkflowOperationsResponse,
} from "@/lib/api/workflow-operations"
import { getWorkflow } from "@/lib/api/workflows"

/**
 * The one write path for hands-on authoring — the canvas, the inspector and the
 * step search all go through here.
 *
 * Shared rather than duplicated because two of the three rules are easy to get
 * wrong and invisible when you do: the base version has to be the DRAFT when one
 * exists (or the first edit of a live workflow always conflicts), and a request
 * with no `workflow_id` is a create, whose response carries the new id nobody
 * else can tell you.
 */

/**
 * The version an edit is based on: the draft when there is one, else the live
 * version it branches from. The server compares this and refuses a stale write.
 *
 * Every successful operation already tells us the version it produced, so after
 * the first write of a session the answer is in hand and fetching it again is a
 * round trip before every keystroke-driven save. The cache is only ever written
 * from a server response — never guessed — so a stale entry is impossible; a
 * concurrent edit elsewhere still comes back as `conflict`, which clears it.
 */
const lastKnownVersion = new Map<string, string>()

async function baseVersionOf(workflowId: string): Promise<string | null> {
  const known = lastKnownVersion.get(workflowId)
  if (known) return known
  const workflow = await getWorkflow(workflowId)
  return workflow.draft_version_id ?? workflow.active_version_id ?? null
}

/** Where a new step goes. `null` is the end — the only placement `add_step`
 *  accepts without an anchor, and it validates the pair. */
export type Placement = { placement: "before" | "after"; anchor_step_id: string } | null

export function placementOf(target: Placement): Record<string, unknown> {
  return target ?? {}
}

export async function applyOperations(
  workflowId: string | null,
  operations: WorkflowOperation[],
): Promise<WorkflowOperationsResponse | null> {
  const base = workflowId ? await baseVersionOf(workflowId) : null
  // A batch is one grammar or the other — a document is either a workflow or an
  // agent workflow, never both — so the first op decides where the whole batch
  // goes. Routing HERE rather than at the call sites keeps the base-version and
  // conflict rules above shared: they are the same rules either way.
  const agent = operations.some(isAgentOperation)
  if (agent && !workflowId) {
    // The agent endpoint takes the id in its path, so there is no create form.
    toast.error("That change couldn't be saved yet.")
    return null
  }
  const request = {
    base_version_id: base ?? undefined,
    client_request_id: crypto.randomUUID(),
    operations,
  }
  const result = agent
    ? await runAgentWorkflowOperations(workflowId as string, request)
    : await runWorkflowOperations({ ...request, workflow_id: workflowId ?? undefined })
  const target = result.workflow_id ?? workflowId
  if (result.status !== "applied") {
    // A conflict means our idea of the current version was wrong, so drop it
    // rather than retrying against the same stale id forever.
    if (target) lastKnownVersion.delete(target)
    toast.error(
      result.status === "conflict"
        ? "This workflow changed somewhere else — reopening it will show the current version."
        : (result.problems?.[0]?.message ?? "That change wasn't accepted."),
    )
    return null
  }
  const produced = result.version_id ?? result.current_version_id
  if (target && produced) lastKnownVersion.set(target, produced)
  return result
}

/** Forget a cached version — call when the document is reloaded from elsewhere
 *  (a chat turn publishing a new draft, or the user reopening the workflow). */
export function forgetBaseVersion(workflowId: string): void {
  lastKnownVersion.delete(workflowId)
}

/** The MIME type a dragged palette row carries. Custom rather than `text/plain`
 *  so a drop from anywhere else on the page is ignored instead of authoring a
 *  step out of stray text. */
export const CAPABILITY_DRAG_TYPE = "application/x-repkate-capability"

export type DraggedCapability = { capabilityRef: string; label: string }

export function readDraggedCapability(transfer: DataTransfer): DraggedCapability | null {
  const raw = transfer.getData(CAPABILITY_DRAG_TYPE)
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as DraggedCapability
    return parsed.capabilityRef ? parsed : null
  } catch {
    return null
  }
}
