"use client"

import { useQuery, useQueryClient } from "@tanstack/react-query"

import { getCapabilityIcon, getCapabilityIcons } from "@/lib/api/capability-icons"
import { bundledConnectorIcon } from "@/lib/connector-icon-manifest"

// v2: the map's values changed from third-party CDN URLs to our own routes,
// and v1 caches were written while every icon_url was still NULL. Bumping the
// key retires those instead of serving an empty map for a day.
const STORAGE_KEY = "capability-icons-cache-v2"
const ONE_DAY_MS = 24 * 60 * 60 * 1000
const ICONS_QUERY_KEY = ["capability-icons"] as const

function readCache(): Record<string, string> | undefined {
  if (typeof window === "undefined") return undefined
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as Record<string, string>) : undefined
  } catch {
    return undefined
  }
}

function writeCache(icons: Record<string, string>): void {
  if (typeof window === "undefined") return
  try {
    window.localStorage.setItem(STORAGE_KEY, JSON.stringify(icons))
  } catch {
    // storage full/unavailable (e.g. private browsing) — the in-memory
    // react-query cache still serves the rest of this session fine.
  }
}

/**
 * Every connector's brand icon (connector slug -> URL), fetched once and cached
 * long-term. Icons almost never change, so this is deliberately NOT re-fetched
 * on every mount like normal account data: `initialData` serves instantly from
 * localStorage across page reloads/sessions while react-query still refreshes
 * in the background once a day.
 */
function useCapabilityIcons() {
  return useQuery({
    queryKey: ICONS_QUERY_KEY,
    queryFn: async () => {
      const data = await getCapabilityIcons()
      writeCache(data.icons)
      return data.icons
    },
    initialData: readCache,
    staleTime: ONE_DAY_MS,
    gcTime: Number.POSITIVE_INFINITY,
  })
}

/**
 * Icon URL for ONE connector — cache-first: if the bulk fetch above already has
 * it, that's instant and no request happens. Only a connector missing from the
 * cache (e.g. added to the catalog since it was last refreshed) triggers the
 * single on-demand lookup, whose result is merged back into the shared cache
 * (memory + localStorage) so every other consumer benefits immediately too.
 */
export function useConnectorIcon(connector: string | null | undefined): string | null | undefined {
  const queryClient = useQueryClient()
  const { data: icons } = useCapabilityIcons()
  // Bundled first: a static file under public/ needs no request, no auth and no
  // cache warm-up, and it is the same asset the API would serve anyway. The API
  // is the fallback for a connector added to the catalog since the last build.
  const bundled = connector ? bundledConnectorIcon(connector) : null
  const cached = connector ? icons?.[connector] : undefined

  const { data: fetched } = useQuery({
    queryKey: ["capability-icon", connector],
    queryFn: async () => {
      if (!connector) return null
      const iconUrl = await getCapabilityIcon(connector)
      if (iconUrl) {
        queryClient.setQueryData<Record<string, string>>(ICONS_QUERY_KEY, (prev) => {
          const next = { ...(prev ?? {}), [connector]: iconUrl }
          writeCache(next)
          return next
        })
      }
      return iconUrl
    },
    enabled: !!connector && !bundled && cached === undefined,
    staleTime: ONE_DAY_MS,
  })

  if (!connector) return null
  return bundled ?? cached ?? fetched ?? null
}
