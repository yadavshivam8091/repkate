import { describe, expect, it } from 'vitest';
import { ConnectionTester } from '../connections/tester.js';
import { Registry, type CapabilitySource } from '../registry/registry.js';
import { RepkateAuth } from '../custom/auth.js';
import type { RepkateConnector } from '../custom/types.js';
import * as fixtures from './fixtures/authPieces.js';

const PIECES: Record<string, unknown> = {
  secret: { piece: fixtures.secretTextPiece },
  custom: { piece: fixtures.customAuthPiece },
  dual: { piece: fixtures.dualAuthPiece },
  oauth: { piece: fixtures.oauthOnlyPiece },
  throwing: { piece: fixtures.throwingPiece },
  basic: { piece: fixtures.basicAuthPiece },
};

function tester(connectors: Record<string, RepkateConnector> = {}): ConnectionTester {
  const source: CapabilitySource = {
    get: async () => {
      throw new Error('capability source must not be used for connection testing');
    },
  };
  const load = async (provider: string) => PIECES[provider] as Record<string, unknown>;
  return new ConnectionTester(new Registry(source, 60_000, load), connectors);
}

describe('ConnectionTester.test', () => {
  it('unwraps a single-value credential for a SECRET_TEXT piece', async () => {
    expect(await tester().test('secret', { api_key: 'good-key' })).toEqual({
      valid: true,
      tested: true,
    });
  });

  it('reports the provider reason when the credential is rejected', async () => {
    expect(await tester().test('secret', { api_key: 'wrong' })).toEqual({
      valid: false,
      tested: true,
      error: 'Invalid API Key.',
    });
  });

  it('camelCases snake_case credentials for a CUSTOM_AUTH piece', async () => {
    expect(await tester().test('custom', { shop_name: 'acme', admin_token: 'good-token' })).toEqual({
      valid: true,
      tested: true,
    });
  });

  it('picks the testable option when a piece also offers OAuth2', async () => {
    expect(await tester().test('dual', { bot_token: 'xoxb-good' })).toEqual({
      valid: true,
      tested: true,
    });
  });

  it('reports tested:false when the piece publishes no validate at all', async () => {
    // OAuth2-only: a completed token exchange is the proof, so there is nothing
    // to call — and we must not claim the credential was verified.
    expect(await tester().test('oauth', { access_token: 'ya29.x' })).toEqual({
      valid: true,
      tested: false,
    });
  });

  it('never runs a service-account validate against an OAuth2 credential', async () => {
    // Gmail/Slack shape: OAUTH2 (no validate) + a testable token option. Running
    // the latter against an access_token reports a bogus "invalid key" for a
    // credential that was never of that kind.
    expect(await tester().test('dual', { access_token: 'ya29.x' })).toEqual({
      valid: true,
      tested: false,
    });
  });

  it('reports untested when no testable option fits the credential shape', async () => {
    // custom requires shopName+adminToken; an unrelated key matches nothing, and a
    // confidently wrong "invalid" would fail a connection that may be fine.
    expect(await tester().test('custom', { unrelated_key: 'x' })).toEqual({
      valid: true,
      tested: false,
    });
  });

  it('treats a throwing validate as a failed test, not a service fault', async () => {
    expect(await tester().test('throwing', { api_key: 'anything' })).toEqual({
      valid: false,
      tested: true,
      error: 'connect ECONNREFUSED',
    });
  });

  it('returns a verdict when credential mapping itself throws', async () => {
    // Mapping ran outside the try, so a bad credential shape escaped as a 502
    // "transient" — which the backend reads as "could not test" and then stores
    // the connection anyway. It has to come back as a verdict instead.
    const hostile = { get bot_token(): string { throw new TypeError('bad shape'); } };

    const result = await tester().test('custom', hostile as unknown as Record<string, unknown>);

    expect(result.tested).toBe(true);
    expect(result.valid).toBe(false);
  });

  // ─── custom connectors (RepkateRunner) ──────────────────────────────────────

  it('tests a custom connector by name instead of loading an Activepieces piece', async () => {
    // Before this the tester went straight to the npm loader, so a custom
    // connector failed with "piece could not be loaded" — read by the backend as
    // "untested", which stores the credential unverified.
    const piece: RepkateConnector = {
      provider: 'myntra',
      auth: RepkateAuth.secretText({ name: 'api_key', displayName: 'API Key', secret: true }),
      validate: async ({ auth }) => ({ valid: (await auth.getToken()) === 'good-key' }),
      actions: {},
    };

    expect(await tester({ myntra: piece }).test('myntra', { api_key: 'good-key' })).toEqual({
      valid: true,
      tested: true,
    });
    expect(await tester({ myntra: piece }).test('myntra', { api_key: 'bad' })).toEqual({
      valid: false,
      tested: true,
      error: 'provider rejected the credential',
    });
  });

  it('reports a custom connector with no validate as untested, not valid', async () => {
    const piece: RepkateConnector = {
      provider: 'myntra',
      auth: RepkateAuth.none(),
      actions: {},
    };

    expect(await tester({ myntra: piece }).test('myntra', {})).toEqual({
      valid: true,
      tested: false,
    });
  });

  it('treats a throwing custom probe as a failed test', async () => {
    const piece: RepkateConnector = {
      provider: 'myntra',
      auth: RepkateAuth.secretText({ name: 'api_key', displayName: 'API Key' }),
      validate: async () => {
        throw new Error('Myntra API 401: re-authenticate');
      },
      actions: {},
    };

    expect(await tester({ myntra: piece }).test('myntra', { api_key: 'k' })).toEqual({
      valid: false,
      tested: true,
      error: 'Myntra API 401: re-authenticate',
    });
  });

  it('still uses the Activepieces path for providers with no custom connector', async () => {
    expect(await tester({ myntra: { provider: 'myntra', auth: RepkateAuth.none(), actions: {} } })
      .test('secret', { api_key: 'good-key' })).toEqual({ valid: true, tested: true });
  });
});

describe('ConnectionTester — BASIC_AUTH selection', () => {
  it('runs a BASIC_AUTH validate when given a username/password pair', async () => {
    // BASIC_AUTH options declare no `props`, so the CUSTOM_AUTH shape check can
    // never match them. Without an explicit branch these returned "untested"
    // even though the piece publishes a working validate() — 8 providers.
    expect(await tester().test('basic', { username: 'u', password: 'p' })).toEqual({
      valid: true,
      tested: true,
    });
    expect(await tester().test('basic', { username: 'u', password: 'wrong' })).toEqual({
      valid: false,
      tested: true,
      error: 'bad credentials',
    });
  });
});
