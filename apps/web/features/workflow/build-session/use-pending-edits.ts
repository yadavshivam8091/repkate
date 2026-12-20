"use client"

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react"

import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"

import { applyOpsLocally, plannedStepId } from "./pending-edits"
import { applyOperations } from "./authoring"
import { usePendingStore, NO_OPS } from "./pending-edits-store"

/**
 * Hands-on edits, held in the UI and persisted on an explicit Save.
 *
 * Every canvas edit used to POST to `/workflows/operations` the moment you made
 * it — a round trip per keystroke-commit, per dropped node, per wired variable.
 * Here the edits accumulate as a buffer of operations and the canvas renders the
 * base draft with that buffer applied (`applyOpsLocally`), so you see your work
 * immediately with no server call. Save flushes the WHOLE buffer in one
 * operations request — the endpoint already applies a batch atomically and
 * validates it as a unit, so a rejected change takes nothing with it and your
 * edits stay in the buffer to fix.
 *
 * The buffer lives in a Zustand store (`pending-edits-store`) that persists to
 * localStorage, so a reload or an accidental tab close doesn't lose unsaved
 * work — it's keyed by the session id and comes back when the builder reopens.
 *
 * The one rule that keeps this honest: before anything else writes to the same
 * draft (a chat turn, a schedule, leaving the page), the buffer must be flushed
 * first — otherwise the server draft moves under the local doc and the next Save
 * conflicts. Callers do that through `save()`.
 */
export type PendingEdits = {
  /** The base draft with the buffer applied — what the canvas renders. Null
   *  until a base document exists (a fresh, not-yet-composed session). */
  doc: WorkflowJson | null
  ops: WorkflowOperation[]
  dirty: boolean
  saving: boolean
  /** Queue one operation. Applied locally at once; sent to the server on Save.
   *  For `add_step` it returns the step id the client minted — the SAME id the
   *  server will assign — so the caller can select/configure the new step. */
  push: (op: WorkflowOperation) => string | undefined
  /** Persist the buffer in one batched request. Resolves to the effective
   *  workflow id (the existing one, or the id a create-on-Save just minted) on
   *  success, or null if the server rejected it (the buffer is kept so the user
   *  can fix and retry). An empty buffer resolves to the current id — safe to
   *  call as a flush. */
  save: () => Promise<string | null>
  /** Throw the buffer away, reverting the canvas to the saved draft. */
  discard: () => void
}

export function usePendingEdits(
  base: WorkflowJson | null,
  workflowId: string | null,
  onSaved?: (workflowId: string | null) => void,
  /** Stable id (the session id) the buffer is stored under, so unsaved edits
   *  survive a reload. */
  persistKey?: string | null,
): PendingEdits {
  const key = persistKey ?? "__memory__"
  const ops = usePendingStore((state) => state.bySession[key] ?? NO_OPS)
  const setOps = usePendingStore((state) => state.setOps)
  const [saving, setSaving] = useState(false)

  // Rehydrate the persisted buffer once on mount. The store uses
  // `skipHydration`, so nothing is read during render (SSR-safe); this pulls the
  // saved buffer in just after mount, which is the reload recovery.
  useEffect(() => {
    void usePendingStore.persist.rehydrate()
  }, [])

  // `onSaved` is usually an inline arrow — a ref keeps `save` stable so the
  // canvas doesn't recompute its nodes every render.
  const onSavedRef = useRef(onSaved)
  onSavedRef.current = onSaved

  const doc = useMemo(
    () => (base ? applyOpsLocally(base, ops) : base),
    [base, ops],
  )

  const push = useCallback(
    (op: WorkflowOperation): string | undefined => {
      // Read the freshest buffer from the store, not the render-time `ops`, so
      // two pushes in one tick don't clobber each other.
      const current = usePendingStore.getState().bySession[key] ?? []
      // A client-added step needs its id NOW, so it renders and any later op (a
      // variable wired into it) can reference it — derived from the doc WITH the
      // buffer applied, exactly as the server derives it from the same batch.
      if (op.op === "add_step") {
        const localDoc = base
          ? applyOpsLocally(base, current)
          : ({ steps: [] } as unknown as WorkflowJson)
        const stepId = op.step_id || plannedStepId(localDoc, op)
        setOps(key, [...current, { ...op, step_id: stepId }])
        return stepId
      }
      setOps(key, [...current, op])
      return undefined
    },
    [base, key, setOps],
  )

  const save = useCallback(async () => {
    const snapshot = usePendingStore.getState().bySession[key] ?? []
    if (snapshot.length === 0) return workflowId
    setSaving(true)
    try {
      const result = await applyOperations(workflowId, snapshot)
      if (!result) return null // applyOperations already surfaced the reason
      const savedId = result.workflow_id ?? workflowId
      // Drop exactly what we sent; anything pushed WHILE saving is preserved.
      const now = usePendingStore.getState().bySession[key] ?? []
      setOps(key, now.slice(snapshot.length))
      onSavedRef.current?.(savedId)
      return savedId
    } finally {
      setSaving(false)
    }
  }, [key, workflowId, setOps])

  const discard = useCallback(() => setOps(key, []), [key, setOps])

  return { doc, ops, dirty: ops.length > 0, saving, push, save, discard }
}

const PendingEditsContext = createContext<PendingEdits | null>(null)

export const PendingEditsProvider = PendingEditsContext.Provider

/** The buffer, for a call-site deep in the tree. Throws outside the provider so
 *  a stray edit can never silently miss the buffer and hit the server alone.
 *  Use only where editing is possible — i.e. under the build session. */
export function usePendingEditsCtx(): PendingEdits {
  const ctx = useContext(PendingEditsContext)
  if (!ctx) throw new Error("usePendingEditsCtx used outside PendingEditsProvider")
  return ctx
}

/** The buffer if there is one, else null. For a component that renders BOTH in
 *  the editable build session and in read-only surfaces (the canvas is shared)
 *  — a read-only render has no provider and no edits to make. */
export function usePendingEditsOptional(): PendingEdits | null {
  return useContext(PendingEditsContext)
}
