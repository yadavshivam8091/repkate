import { config } from '../config.js';
import { classify, ConnectorError } from '../errors.js';
import type { ResolvedAuth } from '../types.js';

/**
 * Redeems a connection_id for the credential a piece needs — never a raw
 * secret over any other channel, and never held longer than one call.
 *
 * Deliberately a dumb proxy: an ActivePieces auth value's exact shape (a bare
 * secret string, {username, password}, or the rich OAuth2 object with
 * access_token/refresh_token/client_id/client_secret/claimed_at/data — verified
 * against @activepieces/shared) is the VAULT's problem to construct correctly.
 * We forward whatever it returns straight into context.auth, untouched.
 */
export class CredentialClient {
  constructor(private readonly backendUrl: string, private readonly serviceToken: string) {}

  async resolve(connectionId: string): Promise<ResolvedAuth> {
    let response: Response;
    try {
      response = await fetch(`${this.backendUrl}/api/internal/connections/${connectionId}/resolve`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(this.serviceToken ? { Authorization: `Bearer ${this.serviceToken}` } : {}),
        },
      });
    } catch (error) {
      // The backend being unreachable is transient — it may be a deploy blip.
      throw classify(error);
    }

    if (!response.ok) {
      if (response.status === 404) {
        throw new ConnectorError('permanent', `connection not found: ${connectionId}`);
      }
      throw classify({ status: response.status, message: await safeText(response) });
    }
    return (await response.json()) as ResolvedAuth;
  }
}

async function safeText(response: Response): Promise<string> {
  try {
    return await response.text();
  } catch {
    return '';
  }
}
