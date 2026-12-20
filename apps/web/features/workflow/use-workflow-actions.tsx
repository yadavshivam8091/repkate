"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"
import { useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"

import {
  deleteWorkflow,
  pauseWorkflow,
  resumeWorkflow,
  triggerRun,
} from "@/lib/api/workflows"
import { useConfirm } from "@/lib/hooks/use-confirm"
import { useStartWorkflow } from "./use-start-workflow"

/**
 * Every operation you can perform ON a workflow from a list: run it, open its
 * builder, pause/resume it, delete it.
 *
 * A hook rather than table-local handlers because the same row of controls is
 * wanted on the dashboard, /workflows, and the workflow detail page — three
 * copies of "call the endpoint, toast, invalidate" is three places for the
 * invalidation keys to drift out of sync.
 *
 * All four endpoints already existed on the backend; only the pause/resume/
 * delete CLIENTS were missing (see lib/api/workflows.ts).
 *
 * Deliberately NOT here: duplicate. There is no clone endpoint anywhere in the
 * API, and a menu item that cannot work is worse than one that is absent.
 *
 * Run / pause / resume / delete all CONFIRM first. These sit as small icons in
 * a dense row, inches from Edit — a mis-click fires a real run against live
 * connectors, or stops a workflow someone depends on, with no undo. The caller
 * must render the returned `dialog` once.
 */
export function useWorkflowActions(workflowId: string, workflowName?: string) {
  const router = useRouter()
  const queryClient = useQueryClient()
  const { openWorkflow } = useStartWorkflow()
  const { confirm, dialog } = useConfirm()
  const [busy, setBusy] = useState(false)

  /** One shape for all of them: block re-entry, report the outcome, then
   *  refresh whatever listed this workflow so the row reflects reality. */
  const act = async (label: string, fn: () => Promise<unknown>) => {
    if (busy) return
    setBusy(true)
    try {
      await fn()
      toast.success(label)
      await queryClient.invalidateQueries({ queryKey: ["dashboard"] })
      await queryClient.invalidateQueries({ queryKey: ["workflows"] })
    } catch {
      toast.error(`Couldn't ${label.toLowerCase()}. Please try again.`)
    } finally {
      setBusy(false)
    }
  }

  return {
    busy,
    /** Render ONCE in the caller's tree — without it, nothing confirms. */
    dialog,
    /** Fire one run now, outside any schedule. */
    runNow: async () => {
      const ok = await confirm({
        title: "Run this workflow now?",
        description:
          "It will execute immediately against your live connections, outside its normal schedule.",
        confirmLabel: "Run",
      })
      if (ok) await act("Run started", () => triggerRun(workflowId))
    },
    /** Open the BUILDER — the workflow's sticky chat session, not the
     *  read-only detail page. */
    edit: () => void openWorkflow(workflowId),
    pause: async () => {
      const ok = await confirm({
        title: "Pause this workflow?",
        description:
          "Scheduled and triggered runs stop until you resume it. Runs already in flight finish.",
        confirmLabel: "Pause",
        destructive: true,
      })
      if (ok) await act("Paused", () => pauseWorkflow(workflowId))
    },
    // Resume does NOT confirm: it restores normal behaviour, and the cost of a
    // mis-click is one extra click to pause again.
    resume: () => act("Resumed", () => resumeWorkflow(workflowId)),
    /**
     * ARCHIVE, not delete — and named for what it does.
     *
     * `DELETE /workflows/{id}` tears down the runtime and sets
     * `status="archived"`: the row and its run history survive, the list simply
     * excludes archived ones. Calling that "Delete … cannot be undone" (as this
     * did) told the user their data was gone when it was not, which is the kind
     * of wrong copy that stops people using a safe action.
     */
    archive: async (name: string) => {
      const ok = await confirm({
        title: `Archive "${name}"?`,
        description:
          "It stops running and leaves this list. Its run history is kept, and support can restore it.",
        confirmLabel: "Archive",
        destructive: true,
      })
      if (ok) await act("Archived", () => deleteWorkflow(workflowId))
    },
    /** Where the read-only detail page lives, for row clicks and Name links. */
    detailHref: `/workflows/${workflowId}`,
    /** Runs filtered to this workflow.
     *
     *  The param is `workflow_id`, NOT `workflow` — features/runs/list reads
     *  `workflow_id` and ignores anything else, so the previous link silently
     *  opened the UNFILTERED runs page. `workflow_name` is what the page uses
     *  to label its filter chip; without it the chip reads "Filtered workflow".
     */
    runsHref: `/runs?workflow_id=${encodeURIComponent(workflowId)}${
      workflowName ? `&workflow_name=${encodeURIComponent(workflowName)}` : ""
    }`,
    openDetail: () => router.push(`/workflows/${workflowId}`),
  }
}
