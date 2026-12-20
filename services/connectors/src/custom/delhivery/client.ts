import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const BASE_URL = 'https://track.delhivery.com/api';

/** Delhivery uses Authorization: Token <key>, not the default Bearer. */
export async function delhiveryFetch(
  method: string, path: string, auth: AuthContext, body?: unknown,
  query?: Record<string, string | undefined>,
): Promise<unknown> {
  const apiKey = auth.credentials.api_key as string;
  if (!apiKey) throw new ConnectorError('permanent', 'Delhivery: missing api_key in credentials');

  const headers: Record<string, string> = {
    'Authorization': `Token ${apiKey}`,
    'Content-Type': 'application/json',
  };

  const url = new URL(BASE_URL + path);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value) url.searchParams.set(key, value);
    }
  }

  const options: RequestInit = { method, headers };
  if (body && method !== 'GET') options.body = JSON.stringify(body);
  const response = await fetch(url.toString(), options);
  const text = await response.text();

  if (response.ok) return JSON.parse(text);

  let parsed: { error?: string; message?: string } = {};
  try { parsed = JSON.parse(text); } catch {}
  const detail = parsed.error ?? parsed.message ?? text.slice(0, 200);

  throw new ConnectorError(
    response.status >= 400 && response.status < 500 && response.status !== 429
      ? 'permanent' : 'transient',
    `Delhivery API ${response.status}: ${detail}`,
  );
}

export async function listWarehouses(auth: AuthContext): Promise<unknown> {
  return delhiveryFetch('GET', '/backend/clientwarehouse/get/', auth);
}
