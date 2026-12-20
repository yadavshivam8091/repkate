"use client"

import { create } from "zustand"
import { createJSONStorage, persist } from "zustand/middleware"

import type { WorkflowOperation } from "@/lib/api/workflow-operations"

/**
 * The workflow edit buffer, in a Zustand store persisted to localStorage.
 *
 * A store with the `persist` middleware rather than a hand-rolled localStorage
 * effect, because persist is the piece actually built for this: versioned
 * storage with migration, a storage abstraction, and rehydration — tested far
 * harder than a bespoke effect would be.
 *
 * Keyed BY SESSION (the id in the URL, which survives a reload) so reopening a
 * builder restores its unsaved edits and two builders never share a buffer. All
 * sessions live under ONE persisted key as a map; the middleware persists a
 * single name and the blob is tiny.
 *
 * Only workflow EDITS live here — field values, step wiring, names. NEVER a
 * credential: connections are server-resolved refs, so nothing sensitive is
 * written to localStorage.
 */
type PendingState = {
  bySession: Record<string, WorkflowOperation[]>
  setOps: (sessionId: string, ops: WorkflowOperation[]) => void
}

export const usePendingStore = create<PendingState>()(
  persist(
    (set) => ({
      bySession: {},
      setOps: (sessionId, ops) =>
        set((state) => {
          const bySession = { ...state.bySession }
          // An empty buffer drops the key — persist writes the smaller blob and
          // a done session leaves no trace.
          if (ops.length === 0) delete bySession[sessionId]
          else bySession[sessionId] = ops
          return { bySession }
        }),
    }),
    {
      name: "repkate:pending-edits",
      version: 1,
      storage: createJSONStorage(() => localStorage),
      partialize: (state) => ({ bySession: state.bySession }),
      // Don't read storage during render — rehydrate in an effect, so the
      // client's first paint matches the server's and Next.js doesn't warn.
      skipHydration: true,
    },
  ),
)

/** A stable empty array for the selector, so an absent session never returns a
 *  fresh reference (which would re-render on every store change). */
export const NO_OPS: WorkflowOperation[] = []
