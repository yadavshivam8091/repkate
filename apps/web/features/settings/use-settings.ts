"use client"

import { useQuery } from "@tanstack/react-query"

import { getSettings } from "@/lib/api/settings"

/** Query the settings view-model (real — GET via getSettings). */
export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: getSettings,
    staleTime: 60_000,
  })
}
