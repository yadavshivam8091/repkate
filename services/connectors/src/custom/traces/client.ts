import type { AuthContext } from '../types.js';
import { ConnectorError } from '../../errors.js';

const BASE_URL = 'https://www.tdscpc.gov.in';

export async function tracesFetch(method: string, path: string, _auth: AuthContext, body?: unknown): Promise<unknown> {
  const headers: Record<string, string> = { 'Content-Type': 'application/json' };
  const opts: RequestInit = { method, headers };
  if (body && method !== 'GET') opts.body = JSON.stringify(body);
  const response = await fetch(BASE_URL + path, opts);
  const text = await response.text();
  if (response.ok) return JSON.parse(text);
  let parsed: { message?: string } = {}; try { parsed = JSON.parse(text); } catch {}
  throw new ConnectorError(response.status >= 400 && response.status < 500 && response.status !== 429 ? 'permanent' : 'transient', `TRACES ${response.status}: ${parsed.message || text}`);
}
