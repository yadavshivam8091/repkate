import { describe, expect, it, vi, afterEach } from 'vitest';
import { CredentialClient } from '../credentials/credentialClient.js';
import { ConnectorError } from '../errors.js';

const originalFetch = global.fetch;

afterEach(() => {
  global.fetch = originalFetch;
});

describe('CredentialClient.resolve', () => {
  it('proxies whatever the backend returns, untouched', async () => {
    const authValue = { type: 'SECRET_TEXT', secret_text: 'shh' };
    global.fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(authValue), { status: 200 }));

    const client = new CredentialClient('http://backend.internal', 'svc-token');
    const result = await client.resolve('conn-1');

    expect(result).toEqual(authValue);
  });

  it('sends the connection id in the path and the service token as a bearer header', async () => {
    global.fetch = vi.fn().mockResolvedValue(new Response('{}', { status: 200 }));
    const client = new CredentialClient('http://backend.internal', 'svc-token');

    await client.resolve('conn-42');

    const [url, init] = (global.fetch as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(url).toBe('http://backend.internal/api/internal/connections/conn-42/resolve');
    expect((init.headers as Record<string, string>).Authorization).toBe('Bearer svc-token');
  });

  it('a 404 is a permanent error — the connection genuinely does not exist', async () => {
    global.fetch = vi.fn().mockResolvedValue(new Response('not found', { status: 404 }));
    const client = new CredentialClient('http://backend.internal', '');

    await expect(client.resolve('conn-1')).rejects.toMatchObject({ kind: 'permanent' } satisfies Partial<ConnectorError>);
  });

  it('an unreachable backend is transient — it may just be a deploy blip', async () => {
    global.fetch = vi.fn().mockRejectedValue(new Error('ECONNREFUSED'));
    const client = new CredentialClient('http://backend.internal', '');

    await expect(client.resolve('conn-1')).rejects.toMatchObject({ kind: 'transient' });
  });
});
