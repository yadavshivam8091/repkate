import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const BASE_URL = 'https://www.mca.gov.in/mcaws';

export async function mca21Fetch(
  method: string, path: string, _auth: AuthContext, body?: unknown,
): Promise<unknown> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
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
    `MCA21 API ${response.status}: ${detail}`,
  );
}
