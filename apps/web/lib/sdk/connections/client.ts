import { apiDelete, apiGet, apiPost } from "@/lib/api/client"

export type ConnectionKind = "oauth2" | "api_key" | "basic" | "guided_login"

export type ConnectionField = {
  name: string
  label?: string
  secret?: boolean
  required?: boolean
}

export type ConnectionConfig = {
  connector: string
  provider: string
  kind: ConnectionKind
  fields: ConnectionField[]
  oauth: { scopes: string[] } | null
  handledByRuntimeBrowserFlow: boolean
}

export type ConnectionStatus = {
  connector: string
  status: "connected" | "failed" | "disconnected" | "not_applicable"
  credentialRef: string | null
  validated: boolean
  reason: string | null
  handledByRuntimeBrowserFlow: boolean
}

export type BeginConnection = {
  status: string
  authorizeUrl: string | null
  /** Returned by older gateway deployments; current engine embeds it in authorizeUrl. */
  state: string | null
  handledByRuntimeBrowserFlow: boolean
}

type ConnectionConfigWire = {
  connector: string
  provider: string
  kind: ConnectionKind
  fields?: ConnectionField[]
  oauth?: { scopes?: string[] } | null
  handled_by_runtime_browser_flow?: boolean
}

type ConnectionStatusWire = {
  connector: string
  status: ConnectionStatus["status"]
  credential_ref?: string | null
  validated?: boolean
  reason?: string | null
  handled_by_runtime_browser_flow?: boolean
}

type BeginConnectionWire = {
  status: string
  authorize_url?: string | null
  state?: string | null
  handled_by_runtime_browser_flow?: boolean
}

function connectionPath(accountId: string, connector: string) {
  return `/api/v1/accounts/${encodeURIComponent(accountId)}/connections/${encodeURIComponent(connector)}`
}

function toConnectionConfig(raw: ConnectionConfigWire): ConnectionConfig {
  return {
    connector: raw.connector,
    provider: raw.provider,
    kind: raw.kind,
    fields: raw.fields ?? [],
    oauth: raw.oauth ? { scopes: raw.oauth.scopes ?? [] } : null,
    handledByRuntimeBrowserFlow: raw.handled_by_runtime_browser_flow ?? false,
  }
}

function toConnectionStatus(raw: ConnectionStatusWire): ConnectionStatus {
  return {
    connector: raw.connector,
    status: raw.status,
    credentialRef: raw.credential_ref ?? null,
    validated: raw.validated ?? false,
    reason: raw.reason ?? null,
    handledByRuntimeBrowserFlow: raw.handled_by_runtime_browser_flow ?? false,
  }
}

/** GET the catalog-declared connection form for one connector. */
export async function getConnectionConfig(accountId: string, connector: string): Promise<ConnectionConfig> {
  return toConnectionConfig(await apiGet<ConnectionConfigWire>(`${connectionPath(accountId, connector)}/config`))
}

/** Begin the OAuth2 authorization redirect. */
export async function beginConnection(accountId: string, connector: string): Promise<BeginConnection> {
  const raw = await apiPost<BeginConnectionWire>(`${connectionPath(accountId, connector)}/begin`, {})
  return {
    status: raw.status,
    authorizeUrl: raw.authorize_url ?? null,
    state: raw.state ?? null,
    handledByRuntimeBrowserFlow: raw.handled_by_runtime_browser_flow ?? false,
  }
}

/** Complete OAuth2 with code/state, or an API-key/basic connection with fields. */
export async function completeConnection(
  accountId: string,
  connector: string,
  body: { code: string; state: string } | { fields: Record<string, string> },
): Promise<ConnectionStatus> {
  return toConnectionStatus(await apiPost<ConnectionStatusWire>(`${connectionPath(accountId, connector)}/complete`, body))
}

/** Run the provider health check again. */
export async function validateConnection(accountId: string, connector: string): Promise<ConnectionStatus> {
  return toConnectionStatus(await apiPost<ConnectionStatusWire>(`${connectionPath(accountId, connector)}/validate`, {}))
}

/** One workflow that references a connection's credential (impact-preview row). */
export type ConnectionUsageWorkflow = {
  workflowId: string
  name: string
  status: string
}

export type ConnectionUsage = {
  connector: string
  inUse: boolean
  workflows: ConnectionUsageWorkflow[]
}

type ConnectionUsageWire = {
  connector: string
  in_use: boolean
  workflows?: Array<{ workflow_id: string; name: string; status: string }>
}

/** GET the impact preview: which workflows use this connection's credential.
 *  Read-only — call before disconnecting to warn the user. */
export async function getConnectionUsage(accountId: string, connector: string): Promise<ConnectionUsage> {
  const raw = await apiGet<ConnectionUsageWire>(`${connectionPath(accountId, connector)}/usage`)
  return {
    connector: raw.connector,
    inUse: raw.in_use,
    workflows: (raw.workflows ?? []).map((w) => ({ workflowId: w.workflow_id, name: w.name, status: w.status })),
  }
}

/** Revoke the connector credential for this account. Pass `force` after the user
 *  has seen the impact list and confirmed (deletes even if a workflow uses it —
 *  only the credential is removed; the workflows are never modified here). */
export async function revokeConnection(accountId: string, connector: string, force = false): Promise<ConnectionStatus> {
  const path = force ? `${connectionPath(accountId, connector)}?force=true` : connectionPath(accountId, connector)
  return toConnectionStatus(await apiDelete<ConnectionStatusWire>(path))
}
