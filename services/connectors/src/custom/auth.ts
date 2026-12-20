/**
 * Our own auth vocabulary for custom connectors.
 *
 * Modelled on Activepieces' `PieceAuth` so a connector written here reads the
 * same way as the ~750 Activepieces connectors we borrow — but owned entirely by this folder.
 * Nothing under `src/custom/` imports Activepieces, so dropping that dependency
 * later is a deletion, not a rewrite.
 */

export interface AuthField {
  /** Wire name — must match the field name the catalog's connection_spec declares. */
  name: string;
  displayName: string;
  description?: string;
  required?: boolean;
  /** Masked in the connect form and never logged. */
  secret?: boolean;
}

export type AuthDeclaration =
  | { type: 'none' }
  | { type: 'secret_text'; field: AuthField }
  | { type: 'basic_auth'; usernameField: string; passwordField: string }
  | { type: 'custom_auth'; props: AuthField[] }
  | {
      type: 'oauth2';
      authUrl: string;
      tokenUrl: string;
      scopes: string[];
      refresh?: boolean;
    };

/** Declaration helpers. `RepkateAuth.oauth2({...})` mirrors `PieceAuth.OAuth2({...})`. */
export const RepkateAuth = {
  none: (): AuthDeclaration => ({ type: 'none' }),
  secretText: (field: AuthField): AuthDeclaration => ({ type: 'secret_text', field }),
  basicAuth: (usernameField = 'username', passwordField = 'password'): AuthDeclaration => ({
    type: 'basic_auth',
    usernameField,
    passwordField,
  }),
  customAuth: (props: AuthField[]): AuthDeclaration => ({ type: 'custom_auth', props }),
  oauth2: (options: {
    authUrl: string;
    tokenUrl: string;
    scopes?: string[];
    refresh?: boolean;
  }): AuthDeclaration => ({
    type: 'oauth2',
    authUrl: options.authUrl,
    tokenUrl: options.tokenUrl,
    scopes: options.scopes ?? [],
    refresh: options.refresh ?? true,
  }),
};

/** Credentials adapted to whatever the declaration needs, handed to actions. */
export interface AuthContext {
  type: AuthDeclaration['type'];
  credentials: Record<string, unknown>;
  /** Ready-to-send headers; refreshes an expired OAuth2 token first. */
  getHeaders(): Promise<Record<string, string>>;
  getToken(): Promise<string>;
}

interface OAuth2Cred {
  access_token?: string;
  refresh_token?: string;
  expires_at?: number;
}

/** Build the context an action receives. Behaviour comes from the connector's
 *  own declaration, never from a guess about the credential's shape. */
export function buildAuthContext(
  declaration: AuthDeclaration,
  raw: unknown,
): AuthContext {
  const credentials = isRecord(raw) ? raw : {};

  if (declaration.type === 'none') {
    return {
      type: 'none',
      credentials: {},
      getHeaders: async () => ({}),
      getToken: async () => '',
    };
  }

  if (declaration.type === 'oauth2') {
    if (typeof credentials.access_token !== 'string') {
      throw new Error('RepkateAuth [oauth2]: missing access_token');
    }
    const cred = credentials as OAuth2Cred;
    const token = () => ensureToken(cred, declaration.tokenUrl, declaration.refresh !== false);
    return {
      type: 'oauth2',
      credentials,
      getHeaders: async () => ({ Authorization: `Bearer ${await token()}` }),
      getToken: token,
    };
  }

  if (declaration.type === 'basic_auth') {
    const user = credentials[declaration.usernameField];
    const pass = credentials[declaration.passwordField];
    if (typeof user !== 'string' || typeof pass !== 'string') {
      throw new Error('RepkateAuth [basic_auth]: missing username or password');
    }
    const encoded = Buffer.from(`${user}:${pass}`).toString('base64');
    return {
      type: 'basic_auth',
      credentials,
      getHeaders: async () => ({ Authorization: `Basic ${encoded}` }),
      getToken: async () => encoded,
    };
  }

  if (declaration.type === 'secret_text') {
    const value = credentials[declaration.field.name];
    if (typeof value !== 'string') {
      throw new Error(`RepkateAuth [secret_text]: missing '${declaration.field.name}'`);
    }
    return {
      type: 'secret_text',
      credentials,
      getHeaders: async () => ({ Authorization: `Bearer ${value}` }),
      getToken: async () => value,
    };
  }

  // custom_auth — the connector reads its own props off `credentials`; there is
  // no single right header, so it gets the values rather than a guess.
  return {
    type: 'custom_auth',
    credentials,
    getHeaders: async () => ({}),
    getToken: async () => {
      throw new Error('RepkateAuth [custom_auth]: no single token — read credentials directly');
    },
  };
}

// ─── OAuth2 token lifecycle ──────────────────────────────────────────────────

const pendingRefreshes = new Map<string, Promise<OAuth2Cred>>();

async function ensureToken(
  cred: OAuth2Cred,
  tokenUrl: string,
  refreshable: boolean,
): Promise<string> {
  if (!isExpired(cred)) return cred.access_token as string;
  if (!refreshable || !cred.refresh_token) {
    throw new Error('RepkateAuth: access_token expired and cannot be refreshed');
  }

  const key = `${tokenUrl}:${cred.refresh_token}`;
  const inFlight = pendingRefreshes.get(key);
  if (inFlight) return (await inFlight).access_token as string;

  const deferred = requestRefresh(tokenUrl, cred.refresh_token);
  pendingRefreshes.set(key, deferred);
  try {
    const fresh = await deferred;
    // In place, so every holder of this credential sees the new token.
    cred.access_token = fresh.access_token;
    cred.refresh_token = fresh.refresh_token || cred.refresh_token;
    if (fresh.expires_at) cred.expires_at = fresh.expires_at;
    return fresh.access_token as string;
  } finally {
    pendingRefreshes.delete(key);
  }
}

function isExpired(cred: OAuth2Cred, bufferSec = 300): boolean {
  if (!cred.expires_at) return false;
  return cred.expires_at <= Math.floor(Date.now() / 1000) + bufferSec;
}

async function requestRefresh(tokenUrl: string, refreshToken: string): Promise<OAuth2Cred> {
  const response = await fetch(tokenUrl, {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ grant_type: 'refresh_token', refresh_token: refreshToken }),
  });
  const body = (await response.json()) as Record<string, unknown>;
  if (!response.ok || !body.access_token) {
    throw new Error(
      `RepkateAuth: OAuth2 refresh error — ${String(body.error_description ?? body.error ?? 'token refresh failed')}`,
    );
  }
  return {
    access_token: body.access_token as string,
    refresh_token: (body.refresh_token as string) || refreshToken,
    expires_at: Math.floor(Date.now() / 1000) + ((body.expires_in as number) || 3600),
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
