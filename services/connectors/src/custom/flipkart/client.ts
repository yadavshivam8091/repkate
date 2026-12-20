import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const BASE_URL = 'https://api.flipkart.net/sellers';

export async function flipkartFetch(
  method: string, path: string, auth: AuthContext, body?: unknown,
  query?: Record<string, string | undefined>,
): Promise<unknown> {
  const headers = await auth.getHeaders();
  headers['Content-Type'] = 'application/json';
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

  let parsed: { message?: string; error_description?: string } = {};
  try { parsed = JSON.parse(text); } catch {}
  const detail = parsed.message ?? parsed.error_description ?? text.slice(0, 200);

  throw new ConnectorError(
    response.status >= 400 && response.status < 500 && response.status !== 429
      ? 'permanent' : 'transient',
    `Flipkart API ${response.status}: ${detail}`,
  );
}
