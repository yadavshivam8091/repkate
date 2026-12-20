"use client"

import { useQuery } from "@tanstack/react-query"

import { getCapabilities } from "@/features/capabilities/api/capabilities"

/** Query the capability catalog (for the @-mention typeahead + command palette). */
export function useCapabilities() {
  return useQuery({
    queryKey: ["capabilities"],
    queryFn: getCapabilities,
    staleTime: 10 * 60_000,
  })
}
