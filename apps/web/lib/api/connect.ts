import { apiPost } from "@/lib/api/client"

export type ConnectSessionStatus = "pending" | "active" | "completed" | "expired" | "failed"

export type ConnectSession = {
  id: string
  portalName: string
  credentialName: string
  sessionToken: string
  status: ConnectSessionStatus
  credentialId: string | null
  profileRef: string | null
  expiresAt: string
  completedAt: string | null
}

type RawSession = {
  id: string
  portal_name: string
  credential_name: string
  session_token: string
  status: ConnectSessionStatus
  credential_id: string | null
  profile_ref: string | null
  expires_at: string
  completed_at: string | null
}

function mapSession(raw: RawSession): ConnectSession {
  return {
    id: raw.id,
    portalName: raw.portal_name,
    credentialName: raw.credential_name,
    sessionToken: raw.session_token,
    status: raw.status,
    credentialId: raw.credential_id,
    profileRef: raw.profile_ref,
    expiresAt: raw.expires_at,
    completedAt: raw.completed_at,
  }
}

export async function createConnectSession(
  portalName: string,
  credentialName: string,
): Promise<ConnectSession> {
  const raw = await apiPost<RawSession>("/api/v1/connect/sessions", {
    portal_name: portalName,
    credential_name: credentialName,
    credential_type: "portal",
  })
  return mapSession(raw)
}



export type OAuthInitiateResponse = { auth_url: string; state: string }


