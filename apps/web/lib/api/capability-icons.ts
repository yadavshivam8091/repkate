import { apiGet } from "@/lib/api/client"

export type CapabilityIconsData = { icons: Record<string, string> } // connector slug -> icon URL

export async function getCapabilityIcons(): Promise<CapabilityIconsData> {
  return apiGet<CapabilityIconsData>("/api/v1/capabilities/icons")
}

/**
 * Single on-demand lookup — for a connector neither bundled under
 * `public/connectors/` nor present in the cached bulk map (i.e. one added to
 * the catalog since this build).
 *
 * Returns the URL, not parsed JSON: the route SERVES the image rather than
 * describing it, so a HEAD is enough to learn whether it exists and the caller
 * hands the same URL to an <img>. That route is unauthenticated by design, so
 * no token is attached.
 */
export async function getCapabilityIcon(connector: string): Promise<string | null> {
  const url = `/api/v1/capabilities/icons/${encodeURIComponent(connector)}`
  try {
    const res = await fetch(url, { method: "HEAD" })
    return res.ok ? url : null
  } catch {
    // Offline, or the API is down — no icon this render. The caller falls back
    // to its generic tile rather than failing the surrounding view.
    return null
  }
}
