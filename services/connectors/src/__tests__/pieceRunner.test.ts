import { describe, expect, it } from 'vitest';
import type { CapabilityDefinition, CapabilityDocument } from '../connectors/types.js';
import { Registry, type CapabilitySource } from '../registry/registry.js';
import { ActivepieceRunner } from '../runner/pieceRunner.js';

function definition(
  action = 'echo',
  overrides: Partial<CapabilityDocument> = {},
): CapabilityDocument {
  return {
    capability_ref: `connector.fake.${action}`,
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
    action,
    type: 'action',
    category: 'connector',
    description: 'Test action',
    tags: ['test', 'fake'],
    input_schema: {
      type: 'object',
      properties: { message: { type: 'string' } },
      required: ['message'],
      additionalProperties: false,
    },
    output_schema: {
      type: 'object',
      properties: { echoed: { type: 'string' } },
      required: ['echoed'],
      additionalProperties: false,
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
      action,
      input_map: { message: 'msg' },
      output_map: { echoed: 'echoed' },
    },
    is_default: true,
    enabled: true,
    ...overrides,
  };
}

function runner(value: CapabilityDefinition): ActivepieceRunner {
  const source: CapabilitySource = { get: async () => value };
  const loadFake = async () => import('./fixtures/fakePiece.js') as Promise<Record<string, unknown>>;
  return new ActivepieceRunner(new Registry(source, 60_000, loadFake));
}

function meta(capability: string) {
  return { capability, accountId: 'acct-1', workflowId: 'wf-1' };
}

describe('ActivepieceRunner.execute', () => {
  it('validates and maps canonical input and output', async () => {
    const value = definition();
    const result = await runner(value).execute(meta(value.capability_ref), '1', {}, { message: 'hello' });

    expect(result.output).toEqual({ echoed: 'hello' });
  });

  it('preserves an undeclared provider result under result', async () => {
    const value = definition('echo', {
      output_schema: {
        type: 'object',
        properties: { result: {} },
        required: ['result'],
      },
      executor: {
        ...definition().executor,
        output_map: { result: '$' },
      },
    });
    const result = await runner(value).execute(meta(value.capability_ref), '1', {}, { message: 'hello' });

    expect(result.output).toEqual({ result: { echoed: 'hello', authSeen: {} } });
  });

  it('rejects missing required canonical input', async () => {
    const value = definition();
    await expect(runner(value).execute(meta(value.capability_ref), '1', {}, {})).rejects.toThrow(
      'invalid input',
    );
  });

  it('passes auth through without reshaping it', async () => {
    const value = definition('echo', {
      output_schema: {
        type: 'object',
        properties: { seen: { type: 'object' } },
        required: ['seen'],
        additionalProperties: false,
      },
      executor: {
        ...definition().executor,
        output_map: { seen: 'authSeen' },
      },
    });
    const auth = { type: 'SECRET_TEXT', secret_text: 'secret' };
    const result = await runner(value).execute(meta(value.capability_ref), '1', auth, { message: 'hi' });

    expect(result.output.seen).toEqual(auth);
  });

  it('adapts canonical credentials from the action auth declaration', async () => {
    const authDefinition = (action: string): CapabilityDefinition => definition(action, {
      connection: 'credential',
      input_schema: { type: 'object' },
      output_schema: {
        type: 'object',
        properties: { seen: {} },
        required: ['seen'],
      },
      executor: {
        ...definition().executor,
        action,
        input_map: {},
        output_map: { seen: 'authSeen' },
      },
    });

    const custom = authDefinition('customAuth');
    const customResult = await runner(custom).execute(
      meta(custom.capability_ref), '1', { bot_token: 'xoxb-secret' }, {},
    );
    expect(customResult.output.seen).toMatchObject({ botToken: 'xoxb-secret' });

    const secret = authDefinition('secretAuth');
    const secretResult = await runner(secret).execute(
      meta(secret.capability_ref), '1', { api_key: 'secret' }, {},
    );
    expect(secretResult.output.seen).toBe('secret');

    const oauth = authDefinition('oauthAuth');
    const oauthValue = { access_token: 'access', token_type: 'Bearer' };
    const oauthResult = await runner(oauth).execute(
      meta(oauth.capability_ref), '1', oauthValue, {},
    );
    expect(oauthResult.output.seen).toEqual(oauthValue);
  });

  it('maps provider errors and collects attachments', async () => {
    const failure = definition('boom', {
      input_schema: { type: 'object' },
      output_schema: { type: 'object' },
      executor: { ...definition().executor, action: 'boom', input_map: {}, output_map: {} },
    });
    await expect(runner(failure).execute(meta(failure.capability_ref), '1', {}, {})).rejects.toMatchObject({
      kind: 'permanent',
    });

    const file = definition('writesAFile', {
      input_schema: { type: 'object' },
      output_schema: {
        type: 'object',
        properties: { ref: { type: 'string' } },
        required: ['ref'],
      },
      executor: {
        ...definition().executor,
        action: 'writesAFile',
        input_map: {},
        output_map: { ref: 'fileRef' },
      },
    });
    const result = await runner(file).execute(meta(file.capability_ref), '1', {}, {});
    expect(result.attachments[0]?.fileName).toBe('report.pdf');
  });
});
