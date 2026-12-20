import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const BASE_URL = 'https://api.phonepe.com/apis/hermes';

export async function phonepeFetch(
  method: string, path: string, auth: AuthContext, body?: unknown,
): Promise<unknown> {
  const headers = await auth.getHeaders();
  headers['Content-Type'] = 'application/json';
  const url = BASE_URL + path;
  const opts: RequestInit = { method, headers };
  if (body && method !== 'GET') opts.body = JSON.stringify(body);
  const response = await fetch(url, opts);
  const text = await response.text();

  if (response.ok) return JSON.parse(text);

  let parsed: { message?: string } = {};
  try { parsed = JSON.parse(text); } catch {}
  const detail = parsed.message ?? text.slice(0, 200);

  throw new ConnectorError(
    response.status >= 400 && response.status < 500 && response.status !== 429
      ? 'permanent' : 'transient',
    `PhonePe ${response.status}: ${detail}`,
  );
}
