import { apiDelete, apiGet, apiPost } from "@/lib/api/client"

export type CredentialType =
  | "portal"
  | "api_key"
  | "basic_auth"
  | "oauth2"
  | "oauth_token"
  | "username_password"
  | "service_account"

export type CredentialItem = {
  id: string
  accountId: string
  name: string
  credentialType: CredentialType
  keyVersion: string
  lastRotatedAt: string | null
  createdAt: string
  updatedAt: string
}

export type CreateCredentialRequest = {
  name: string
  credential_type: CredentialType
  secret: string
}

export async function listCredentials(): Promise<CredentialItem[]> {
  const rows = await apiGet<Array<{
    id: string
    account_id: string
    name: string
    credential_type: CredentialType
    key_version: string
    last_rotated_at: string | null
    created_at: string
    updated_at: string
  }>>("/api/v1/credentials")
  return rows.map((r) => ({
    id: r.id,
    accountId: r.account_id,
    name: r.name,
    credentialType: r.credential_type,
    keyVersion: r.key_version,
    lastRotatedAt: r.last_rotated_at,
    createdAt: r.created_at,
    updatedAt: r.updated_at,
  }))
}

export async function createCredential(body: CreateCredentialRequest): Promise<CredentialItem> {
  const r = await apiPost<{
    id: string
    account_id: string
    name: string
    credential_type: CredentialType
    key_version: string
    last_rotated_at: string | null
    created_at: string
    updated_at: string
  }>("/api/v1/credentials", body)
  return {
    id: r.id,
    accountId: r.account_id,
    name: r.name,
    credentialType: r.credential_type,
    keyVersion: r.key_version,
    lastRotatedAt: r.last_rotated_at,
    createdAt: r.created_at,
    updatedAt: r.updated_at,
  }
}

export async function deleteCredential(credentialId: string, opts: { force?: boolean } = {}): Promise<void> {
  const query = opts.force ? "?force=true" : ""
  await apiDelete(`/api/v1/credentials/${credentialId}${query}`)
}
