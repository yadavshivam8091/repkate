import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const BASE_URL = 'https://www.profitbookshq.com';

/** ProfitBooks cloud accounting API. Base API discovery effort — the API
 *  is not publicly documented. Adjust endpoints after confirming with
 *  ProfitBooks support or from API discovery. */
export async function profitbooksFetch(
  method: string, path: string, auth: AuthContext, body?: unknown,
): Promise<unknown> {
  const headers = await auth.getHeaders();
  const email = auth.credentials.email as string;
  if (email) headers['X-User-Email'] = email;
  headers['Content-Type'] = 'application/json';
  const url = BASE_URL + path;
  const opts: RequestInit = { method, headers };
  if (body && method !== 'GET') opts.body = JSON.stringify(body);
  const response = await fetch(url, opts);
  const text = await response.text();

  if (response.ok) return JSON.parse(text);

  let parsed: { message?: string; error?: string } = {};
  try { parsed = JSON.parse(text); } catch {}
  const detail = parsed.message ?? parsed.error ?? text.slice(0, 200);

  throw new ConnectorError(
    response.status >= 400 && response.status < 500 && response.status !== 429
      ? 'permanent' : 'transient',
    `ProfitBooks API ${response.status}: ${detail}`,
  );
}
