"use client"

import { getVersionJson, getWorkflow } from "@/lib/api/workflows"
import { SCHEMA_VERSION_BY_KIND, type WorkflowJson } from "@/lib/sdk/contract/workflow-json"

/** The composed draft + which refs are already connected, for the build session. */
export type WorkflowDraft = {
  /** Null for new chat sessions with nothing composed yet — the agent builds it live. */
  workflow: WorkflowJson | null
  connectedRefs: string[]
}

/**
 * Load the build-session draft (real data only — no mock scaffold).
 * - Real workflow sessions (wf_ prefix): fetch identity → draft version JSON → WorkflowJson.
 * - New chat sessions (local/control-plane ids): no saved workflow yet → null. The agent
 *   composes it live and the build session hydrates from STATE_SNAPSHOT on the chat stream.
 */
export async function getWorkflowDraft(sessionId: string): Promise<WorkflowDraft> {
  if (!sessionId.startsWith("wf_")) {
    return { workflow: null, connectedRefs: [] }
  }

  try {
    const detail = await getWorkflow(sessionId)
    const versionId = detail.draft_version_id ?? detail.active_version_id
    if (!versionId) {
      return { workflow: null, connectedRefs: [] }
    }
    const raw = await getVersionJson(sessionId, versionId)
    const workflow = raw as unknown as WorkflowJson
    // Which centre the builder draws — the canvas, or the agent stage — hangs
    // off `schemaVersion`, so it is resolved once here rather than by each
    // consumer asking a second endpoint. The document wins when it says; the
    // record is the fallback; neither saying so means an ordinary workflow.
    workflow.schemaVersion =
      workflow.schemaVersion ?? SCHEMA_VERSION_BY_KIND[detail.kind ?? "workflow"]
    // connectedRefs come from the SSE stream (deferred); start empty for real sessions.
    return { workflow, connectedRefs: [] }
  } catch {
    // No mock fallback — surface "nothing composed yet" rather than fake data.
    return { workflow: null, connectedRefs: [] }
  }
}
