import { apiGet } from "@/lib/api/client"

export type BrowserProfile = {
  id: string
  portalName: string
  profileRef: string
  credentialId: string | null
  createdAt: string
}

export async function listProfiles(): Promise<BrowserProfile[]> {
  const rows = await apiGet<Array<{
    id: string
    portal_name: string
    profile_ref: string
    credential_id: string | null
    created_at: string
  }>>("/api/v1/connect/profiles")
  return rows.map((r) => ({
    id: r.id,
    portalName: r.portal_name,
    profileRef: r.profile_ref,
    credentialId: r.credential_id,
    createdAt: r.created_at,
  }))
}
