import { apiGet } from "@/lib/api/client"

/** The view class the catalog assigns an action — which body renders it.
 *  Server-owned vocabulary, assigned to every action in the catalog. Only the
 *  classes with a registered body render specially; the rest fall to the
 *  generic form, so a new class is safe to add server-side at any time. */
export type CapabilityClass =
  // compose + data shapes (custom bodies today)
  | "message"
  | "email"
  | "table"
  // platform-owned
  | "agent"
  | "logic"
  | "approval"
  | "transform"
  | "browser"
  // the long tail — generic form for now, each a future body
  | "read"
  | "record"
  | "file"
  | "http"
  | "trigger"
  // nothing special about this action — a plain form, stated explicitly
  | "general"

/** Subset of `GET /capabilities/{ref}` the card rendering needs. */
export type CapabilityDetailOut = {
  capability_ref: string
  label: string
  display_name: string
  description: string
  capability_class: CapabilityClass | null
  input_schema: Record<string, unknown>
  output_schema: Record<string, unknown>
}

export async function getCapabilityDetail(ref: string): Promise<CapabilityDetailOut> {
  return apiGet<CapabilityDetailOut>(`/api/v1/capabilities/${encodeURIComponent(ref)}`)
}
