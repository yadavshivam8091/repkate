import { describe, expect, it } from 'vitest';
import { buildServer } from '../app.js';
import { config } from '../config.js';
import { ConnectionTester } from '../connections/tester.js';
import type { CapabilityDefinition, CapabilityDocument } from '../connectors/types.js';
import type { CredentialClient } from '../credentials/credentialClient.js';
import { Registry, type CapabilitySource } from '../registry/registry.js';
import { ActivepieceRunner } from '../runner/pieceRunner.js';
import { RepkateRunner } from '../runner/repkateRunner.js';
import { SemaphoreRegistry } from '../concurrency/semaphore.js';

function definition(overrides: Partial<CapabilityDocument> = {}): CapabilityDocument {
  return {
    capability_ref: 'connector.fake.echo',
    version: '1',
    provider: 'fake',
    display_name: 'Fake',
    provider_description: 'Fake test piece',
    icon_url: null,
    connection: 'none',
    connection_specs: [],
    show_on_ui: true,
    featured: 'f3',
    display_category: 'Developer Tools',
    long_description: 'Fake test piece for unit testing.',
    action: 'echo',
    type: 'action',
    category: 'connector',
    description: 'Test action',
    tags: ['test', 'fake'],
    input_schema: {
      type: 'object',
      properties: { message: { type: 'string' } },
      required: ['message'],
    },
    output_schema: {
      type: 'object',
      properties: { echoed: { type: 'string' } },
      required: ['echoed'],
    },
    safety: {
      effect: 'read',
      risk: 'low',
      requires_approval: false,
      supports_idempotency: false,
    },
    executor: {
      runner: 'ActivepieceRunner',
      provider: 'fake',
      action: 'echo',
      input_map: { message: 'msg' },
      output_map: { echoed: 'echoed' },
    },
    is_default: true,
    enabled: true,
    ...overrides,
  };
}

function authedServer() {
  // config is read once at import, so flip the token for the duration of the build.
  const previous = config.inboundToken;
  (config as { inboundToken: string }).inboundToken = 'test-token';
  try {
    return server();
  } finally {
    (config as { inboundToken: string }).inboundToken = previous;
  }
}

function server(
  credentials: Partial<CredentialClient> = { resolve: async () => ({ api_key: 'k' }) },
  value: CapabilityDefinition = definition(),
) {
  const source: CapabilitySource = { get: async () => value };
  const loadFake = async () => import('./fixtures/fakePiece.js') as Promise<Record<string, unknown>>;
  const registry = new Registry(source, 60_000, loadFake);
  return buildServer({
    runner: new ActivepieceRunner(registry),
    repkateRunner: new RepkateRunner(registry, {}),
    registry,
    credentials: credentials as CredentialClient,
    semaphores: new SemaphoreRegistry(10),
    connections: new ConnectionTester(registry),
  });
}

describe('POST /v1/execute', () => {
  it('uses the pinned capability version and returns canonical output', async () => {
    const response = await server().inject({
      method: 'POST',
      url: '/v1/execute',
      payload: {
        capability: 'connector.fake.echo',
        capability_version: '1',
        connection_id: null,
        input: { message: 'hello' },
      },
    });

    expect(response.statusCode).toBe(200);
    expect(response.json()).toEqual({ status: 'ok', output: { echoed: 'hello' } });
  });

  it('resolves connection_id before execution', async () => {
    let resolvedWith: string | undefined;
    const response = await server(
      {
        resolve: async (id: string) => {
          resolvedWith = id;
          return { api_key: 'k' };
        },
      },
      definition({ connection: 'credential' }),
    ).inject({
      method: 'POST',
      url: '/v1/execute',
      payload: {
        capability: 'connector.fake.echo',
        capability_version: '1',
        connection_id: 'conn-42',
        input: { message: 'hello' },
      },
    });

    expect(response.statusCode).toBe(200);
    expect(resolvedWith).toBe('conn-42');
  });

  it('refuses a credential capability with no connection instead of retrying forever', async () => {
    // Without the guard the piece dereferences an undefined context.auth and throws
    // a bare TypeError, which classify() can only read as transient — so the engine
    // would retry a call that can never succeed.
    const response = await server(
      { resolve: async () => ({}) },
      definition({ connection: 'credential' }),
    ).inject({
      method: 'POST',
      url: '/v1/execute',
      payload: {
        capability: 'connector.fake.echo',
        capability_version: '1',
        connection_id: null,
        input: { message: 'hello' },
      },
    });

    expect(response.statusCode).toBe(400);
    expect(response.json()).toMatchObject({ status: 'error', kind: 'permanent' });
    expect(response.json().message).toContain('requires a');
  });
});

describe('inbound auth', () => {
  it('rejects a /v1 request with no bearer token when a token is configured', async () => {
    // /v1/connections/test receives PLAINTEXT credentials, so an unauthenticated
    // caller must never reach it once a token is configured.
    const response = await authedServer().inject({
      method: 'POST',
      url: '/v1/connections/test',
      payload: { provider: 'fake', credentials: { api_key: 'x' } },
    });

    expect(response.statusCode).toBe(401);
  });

  it('rejects a wrong token', async () => {
    const response = await authedServer().inject({
      method: 'POST',
      url: '/v1/execute',
      headers: { authorization: 'Bearer not-the-token' },
      payload: {
        capability: 'connector.fake.echo',
        capability_version: '1',
        connection_id: null,
        input: { message: 'hello' },
      },
    });

    expect(response.statusCode).toBe(401);
  });

  it('accepts the configured token', async () => {
    const response = await authedServer().inject({
      method: 'POST',
      url: '/v1/execute',
      headers: { authorization: 'Bearer test-token' },
      payload: {
        capability: 'connector.fake.echo',
        capability_version: '1',
        connection_id: null,
        input: { message: 'hello' },
      },
    });

    expect(response.statusCode).toBe(200);
  });

  it('leaves /health open so a container healthcheck needs no secret', async () => {
    const response = await authedServer().inject({ method: 'GET', url: '/health' });

    expect(response.statusCode).toBe(200);
  });
});
