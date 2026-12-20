import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  PROVIDER_TEST_PROBES,
  probeHeaders,
  probeUrlWithQueryAuth,
  resolveProbeUrl,
  type ProviderProbe,
} from '../scripts/provider-test-probes.js';
import { ConnectionTester } from '../connections/tester.js';
import { Registry, type CapabilitySource } from '../registry/registry.js';

/** A piece with auth but NO validate() — the case the probe exists for. */
const noValidatePiece = {
  displayName: 'Bamboohr',
  auth: {
    type: 'CUSTOM_AUTH',
    props: { companyDomain: { type: 'SHORT_TEXT' }, apiKey: { type: 'SECRET_TEXT' } },
  },
  actions: () => ({}),
};

function tester(): ConnectionTester {
  const source: CapabilitySource = { get: async () => { throw new Error('unused'); } };
  return new ConnectionTester(new Registry(source, 60_000, async () => ({ piece: noValidatePiece })));
}

afterEach(() => vi.unstubAllGlobals());

function stubFetch(status: number) {
  const spy = vi.fn(async () => new Response('{}', { status }));
  vi.stubGlobal('fetch', spy);
  return spy;
}

describe('probe auth schemes', () => {
  it('attaches the credential the way each provider actually wants it', () => {
    expect(probeHeaders({ url: 'u', auth: { kind: 'bearer' } }, 'tok').Authorization)
      .toBe('Bearer tok');

    // BambooHR is Basic, not Bearer — sending Bearer 401s a VALID key.
    expect(probeHeaders({ url: 'u', auth: { kind: 'basic', password: 'x' } }, 'tok').Authorization)
      .toBe(`Basic ${Buffer.from('tok:x').toString('base64')}`);

    expect(probeHeaders({ url: 'u', auth: { kind: 'header', header: 'X-Shopify-Access-Token' } }, 'tok'))
      .toMatchObject({ 'X-Shopify-Access-Token': 'tok' });

    expect(probeHeaders({ url: 'u', auth: { kind: 'header', header: 'Authorization', prefix: 'Klaviyo-API-Key ' } }, 'tok').Authorization)
      .toBe('Klaviyo-API-Key tok');
  });

  it('keeps static headers the endpoint demands', () => {
    expect(probeHeaders(PROVIDER_TEST_PROBES.notion, 'tok')['Notion-Version']).toBe('2022-06-28');
  });

  it('puts a query-scheme credential in the URL, not a header', () => {
    const probe: ProviderProbe = { url: 'https://x.test/v1', auth: { kind: 'query', param: 'api_key' } };
    expect(probeUrlWithQueryAuth(probe, 'https://x.test/v1', 'tok')).toBe('https://x.test/v1?api_key=tok');
    expect(probeHeaders(probe, 'tok').Authorization).toBeUndefined();
  });
});

describe('probe URL resolution', () => {
  it('fills a template from the credential', () => {
    expect(resolveProbeUrl(PROVIDER_TEST_PROBES.zendesk, { subdomain: 'acme', api_key: 'k' }))
      .toBe('https://acme.zendesk.com/api/v2/users/me');
  });

  it('refuses to build a URL when a required field is missing', () => {
    // Left literal, `https://${shop_name}.myshopify.com/...` still answers 400
    // and would have been read as a valid credential.
    expect(resolveProbeUrl(PROVIDER_TEST_PROBES.shopify, { api_key: 'k' })).toBeNull();
  });
});

describe('probe verdicts', () => {
  it('2xx is the only thing that proves a credential works', async () => {
    stubFetch(200);
    expect(await tester().test('bamboohr', { api_key: 'k', company_domain: 'acme' }))
      .toEqual({ valid: true, tested: true });
  });

  it.each([401, 403])('%i is the only thing that proves it does not', async (status) => {
    stubFetch(status);
    const result = await tester().test('bamboohr', { api_key: 'k', company_domain: 'acme' });
    expect(result.valid).toBe(false);
    expect(result.tested).toBe(true);
  });

  it.each([400, 404, 500])('%i teaches us nothing, so it stays untested', async (status) => {
    stubFetch(status);
    const result = await tester().test('bamboohr', { api_key: 'k', company_domain: 'acme' });
    expect(result.tested).toBe(false);
    expect(result.valid).toBe(true);
  });

  it('a network failure is untested, never a rejection', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new Error('ECONNREFUSED'); }));
    const result = await tester().test('bamboohr', { api_key: 'k', company_domain: 'acme' });
    expect(result).toMatchObject({ valid: true, tested: false });
  });

  it('never calls the provider when a required field is missing', async () => {
    const spy = stubFetch(200);
    const result = await tester().test('bamboohr', { api_key: 'k' });   // no company_domain
    expect(spy).not.toHaveBeenCalled();
    expect(result).toMatchObject({ valid: true, tested: false });
  });
});

describe('probe map hygiene', () => {
  it('lists no GraphQL/POST-only endpoints that a GET can never authenticate', () => {
    for (const dead of ['linear', 'amplitude', 'segment']) {
      expect(PROVIDER_TEST_PROBES[dead]).toBeUndefined();
    }
  });

  it('declares an explicit scheme for every entry', () => {
    for (const [provider, probe] of Object.entries(PROVIDER_TEST_PROBES)) {
      expect(probe.auth?.kind, provider).toBeTruthy();
    }
  });

  it('declares requires for every templated URL', () => {
    for (const [provider, probe] of Object.entries(PROVIDER_TEST_PROBES)) {
      const fields = [...probe.url.matchAll(/\$\{(\w+)\}/g)].map((m) => m[1]);
      expect(probe.requires ?? [], provider).toEqual(expect.arrayContaining(fields));
    }
  });
});
