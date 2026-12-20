"use client"

import { useMemo } from "react"
import { useQueries } from "@tanstack/react-query"

import { getCapability, type CapabilityDetail } from "@/lib/api/integrations"

/**
 * The catalogue facts for the capabilities a document actually uses, keyed by
 * `capabilityRef`.
 *
 * A document holds a handful of distinct refs, so this is a handful of cached
 * requests — and every one of them is a targeted lookup, not the full catalogue.
 * The alternative was rendering a step from the keys it happens to carry, which
 * shows an empty form for a step just added and calls it "Ready".
 *
 * Three states, and the difference matters on the card: a ref with an answer maps
 * to it, a ref the catalogue does NOT have maps to `null`, and a ref still in
 * flight is absent. Collapsing the middle case into the last one left steps whose
 * capability was retired sitting on "Checking" for ever.
 */
export function useCapabilityMap(refs: string[]): Map<string, CapabilityDetail | null> {
  const unique = [...new Set(refs.filter(Boolean))].sort()
  const results = useQueries({
    queries: unique.map((ref) => ({
      queryKey: ["capability", ref],
      queryFn: () => getCapability(ref),
      // Catalogue rows change on deploy, not during a session.
      staleTime: 10 * 60_000,
      retry: false,
    })),
  })
  const entries = results.flatMap((result, index): [string, CapabilityDetail | null][] => {
    if (result.data) return [[result.data.capabilityRef, result.data]]
    // Settled with nothing: the ref names nothing enabled (a 404 from the detail
    // route). An answer, and a different one from "not yet".
    if (result.isError) return [[unique[index], null]]
    return []
  })
  // Memoised on WHICH refs have answers, not on the array — the canvas puts this
  // map in the deps of the memo that computes its nodes, so a fresh Map each
  // render would recompute the nodes, set them, re-render, and never settle.
  // React Query hands back the same object for a cached ref, so the ref list is
  // a sound identity for the contents.
  const signature = entries.map(([ref, value]) => `${ref}:${value ? "1" : "0"}`).join("|")
  // eslint-disable-next-line react-hooks/exhaustive-deps
  return useMemo(() => new Map(entries), [signature])
}
