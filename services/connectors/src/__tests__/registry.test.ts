import { describe, expect, it, vi } from 'vitest';
import type { CapabilityDefinition, CapabilityDocument } from '../connectors/types.js';
import { Registry, type CapabilitySource } from '../registry/registry.js';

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
    input_schema: { type: 'object', properties: {}, additionalProperties: true },
    output_schema: { type: 'object', properties: {}, additionalProperties: true },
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
      input_map: {},
      output_map: {},
    },
    is_default: true,
    enabled: true,
    ...overrides,
  };
}

function source(value: CapabilityDefinition): CapabilitySource & { get: ReturnType<typeof vi.fn> } {
  return { get: vi.fn(async () => value) };
}

const loadFake = async () => import('./fixtures/fakePiece.js') as Promise<Record<string, unknown>>;

describe('Registry', () => {
  it('fetches one version lazily and caches the resolved action', async () => {
    const catalog = source(definition());
    const registry = new Registry(catalog, 60_000, loadFake);

    const first = await registry.load('connector.fake.echo', '1');
    const second = await registry.load('connector.fake.echo', '1');

    expect(first.action).toBe(second.action);
    expect(catalog.get).toHaveBeenCalledTimes(1);
    expect(catalog.get).toHaveBeenCalledWith('connector.fake.echo', '1');
  });

  it('coalesces concurrent misses into one backend request', async () => {
    const catalog = source(definition());
    const registry = new Registry(catalog, 60_000, loadFake);

    await Promise.all([
      registry.load('connector.fake.echo', '1'),
      registry.load('connector.fake.echo', '1'),
    ]);

    expect(catalog.get).toHaveBeenCalledTimes(1);
  });

  it('refetches only the invalidated capability version', async () => {
    const catalog = source(definition());
    const registry = new Registry(catalog, 60_000, loadFake);
    await registry.load('connector.fake.echo', '1');

    registry.invalidate('connector.fake.echo', '1');
    await registry.load('connector.fake.echo', '1');

    expect(catalog.get).toHaveBeenCalledTimes(2);
  });

  it('rejects disabled definitions and unknown actions', async () => {
    const disabled = new Registry(source(definition({ enabled: false })), 60_000, loadFake);
    await expect(disabled.load('connector.fake.echo', '1')).rejects.toThrow('disabled');

    const missing = definition({
      executor: { ...definition().executor, action: 'not_there' },
    });
    await expect(new Registry(source(missing), 60_000, loadFake).load(
      'connector.fake.echo',
      '1',
    )).rejects.toThrow("action 'not_there'");
  });

  it('rejects an invalid JSON Schema before execution', async () => {
    const invalid = definition({
      output_schema: {
        type: 'object',
        properties: { ts: { type: 'string', required: true } },
      },
    });

    await expect(new Registry(source(invalid), 60_000, loadFake).load(
      'connector.fake.echo',
      '1',
    )).rejects.toThrow('invalid definition');
  });
});
