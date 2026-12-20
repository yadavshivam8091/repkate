/**
 * The wire contract for POST /v1/execute — must match the engine's
 * ExecutionActivities.StepRequest / ExecutorErrors exactly. See
 * docs/architecture/16-workflow-execution-new-design-v1.md §5.
 */

export interface ExecuteRequest {
  capability: string;
  capability_version: string;
  connection_id: string | null;
  /** Already resolved — no {{...}} tokens ever cross this boundary. */
  input: Record<string, unknown>;
  /**
   * Best-effort — passed straight into a piece's context.project/context.flows
   * for the rare piece that reads them. NOT required for this service's own
   * logic (it holds no storage path to build), but the engine still needs
   * account_id when uploading any returned attachments to MinIO — that
   * sourcing gap has no home in RunCommand yet, and stays open there, not here.
   *
   * Deliberately no run_id/step_id/idempotency here at all: idempotency is
   * execution's concern, not this layer's — this service is a dumb wrapper
   * around a SaaS call, nothing here tracks runs, steps, or attempts.
   */
  account_id?: string;
  workflow_id?: string;
}

export interface WireAttachment {
  file_name: string;
  /** base64 — JSON has no binary type. */
  data: string;
}

export interface ExecuteSuccess {
  status: 'ok';
  output: Record<string, unknown>;
  /** Present only if the piece produced a file. This service does not upload
   * anywhere — pushing these to MinIO is execution's job, not this wrapper's. */
  attachments?: WireAttachment[];
}

export type ExecutorErrorKind = 'transient' | 'permanent' | 'rate_limited';

export interface ExecuteError {
  status: 'error';
  kind: ExecutorErrorKind;
  message: string;
  retry_after_sec?: number;
}

export type ExecuteResponse = ExecuteSuccess | ExecuteError;

/**
 * POST /v1/connections/test — the backend asks whether a credential actually
 * works, so the provider-specific "what proves this connection" rule lives with
 * the piece that declares it instead of being restated in backend config.
 *
 * Plaintext credentials cross this boundary because the piece's validate() needs
 * them; nothing is stored here.
 */
export interface TestConnectionRequest {
  provider: string;
  credentials: Record<string, unknown>;
}

export interface TestConnectionResponse {
  valid: boolean;
  /** False when the piece publishes no validate() (OAuth2-only pieces): the
   * credential was NOT proven, so the caller must not read valid:true as tested. */
  tested: boolean;
  error?: string;
}

/**
 * What the credential endpoint returns — an ActivePieces AppConnectionValue,
 * verified against @activepieces/shared: SECRET_TEXT is {type, secret_text},
 * BASIC_AUTH is {type, username, password}, OAUTH2 carries access_token,
 * refresh_token, client_id, client_secret, claimed_at, data, and more.
 *
 * We never model these fields ourselves — constructing the right shape is the
 * vault's job (BE). This service only proxies whatever comes back straight into
 * a piece's `context.auth`.
 */
export type ResolvedAuth = Record<string, unknown>;
