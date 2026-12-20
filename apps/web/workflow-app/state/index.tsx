"use client"

import { createContext, useCallback, useContext } from "react"
import { createStore, useStore, type StoreApi } from "zustand"

/**
 * Client state a layout declares (`layout.state`): tabs, filters, selection —
 * keyed by `$state` path. Records never live here; they stay in the query cache.
 */
type LayoutState = {
  values: Record<string, unknown>
  set: (path: string, value: unknown) => void
}

export type LayoutStore = StoreApi<LayoutState>

export function createLayoutStore(initial: Record<string, unknown>): LayoutStore {
  return createStore<LayoutState>((set) => ({
    values: { ...initial },
    set: (path, value) => set((s) => ({ values: { ...s.values, [path]: value } })),
  }))
}

/** Picked rows per selectable table. `#` keeps it out of reach of `$state`. */
const SELECTION = "#selection"

const StoreContext = createContext<LayoutStore | null>(null)
export const LayoutStoreProvider = StoreContext.Provider

function useLayoutStore(): LayoutStore {
  const store = useContext(StoreContext)
  if (!store) throw new Error("LayoutStoreProvider missing")
  return store
}

export function useStateValue(path: string): unknown {
  return useStore(useLayoutStore(), (s) => s.values[path])
}

export function useStateSnapshot(): Record<string, unknown> {
  return useStore(useLayoutStore(), (s) => s.values)
}

export function useSetState(): (path: string, value: unknown) => void {
  return useStore(useLayoutStore(), (s) => s.set)
}

/** The rows picked in one table. */
export function useSelection(tableId: string): string[] {
  return useStore(useLayoutStore(), (s) => selectionOf(s.values)[tableId] ?? EMPTY)
}

/** Every picked row on the page — what `{"$selection": true}` resolves to. */
export function useSelected(): string[] {
  return Object.values(useStore(useLayoutStore(), (s) => selectionOf(s.values))).flat()
}

export function useSetSelection(tableId: string): (keys: string[]) => void {
  const store = useLayoutStore()
  return useCallback(
    (keys) => {
      const { values, set } = store.getState()
      set(SELECTION, { ...selectionOf(values), [tableId]: keys })
    },
    [store, tableId],
  )
}

const EMPTY: string[] = []
const NONE: Record<string, string[]> = {}

/** Stable references both ways, so a render never re-subscribes on a fresh object. */
function selectionOf(values: Record<string, unknown>): Record<string, string[]> {
  return (values[SELECTION] as Record<string, string[]> | undefined) ?? NONE
}
