import { describe, expect, it } from 'vitest';
import type { CapabilityDefinition, CapabilityDocument } from '../connectors/types.js';
import { Registry, type CapabilitySource } from '../registry/registry.js';
import { RepkateRunner } from '../runner/repkateRunner.js';
import { RepkateAuth, buildAuthContext } from '../custom/auth.js';
import { flipkart } from '../custom/flipkart/index.js';
import { meesho } from '../custom/meesho/index.js';
import { tally } from '../custom/tally/index.js';
import { shiprocket } from '../custom/shiprocket/index.js';
import { delhivery } from '../custom/delhivery/index.js';
import { phonepe } from '../custom/phonepe/index.js';
import { paytm } from '../custom/paytm/index.js';
import { bharatpe } from '../custom/bharatpe/index.js';
import { gstn } from '../custom/gstn/index.js';
import { mca21 } from '../custom/mca21/index.js';
import type { ConnectorAction, AuthContext, RepkateConnector } from '../custom/types.js';

/** The runner resolves connectors by provider, so tests hand it a registry with
 *  flipkart's real actions plus whatever the case overrides. */
function connectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { flipkart: { ...flipkart, actions: { ...flipkart.actions, ...overrides } } };
}

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function registryFor(def: CapabilityDefinition): Registry {
  const source: CapabilitySource = { get: async () => def };
  return new Registry(source, 60_000);
}

function meta(capability: string) {
  return { capability, accountId: 'acct-1', workflowId: 'wf-1' };
}

function flipkartDef(action: string, overrides: Partial<CapabilityDocument> = {}): CapabilityDefinition {
  return {
    capability_ref: `connector.flipkart.${action}`,
    version: '1',
    provider: 'flipkart',
    display_name: 'Flipkart Seller',
    provider_description: 'Flipkart marketplace seller API',
    icon_url: null,
    connection: 'oauth',
    connection_specs: [
      { kind: 'oauth2', oauth: { auth_url: 'https://api.flipkart.net/oauth/authorize', token_url: 'https://api.flipkart.net/oauth/token', scopes: ['Seller_Api'], refresh: true } },
      { kind: 'api_key', fields: [{ name: 'app_id', label: 'Application ID', secret: false, required: true }, { name: 'app_secret', label: 'Application Secret', secret: true, required: true }] },
    ],
    show_on_ui: true,
    featured: 'f1',
    display_category: 'E-Commerce',
    long_description: 'Flipkart seller integration.',
    action,
    type: 'action',
    category: 'connector',
    description: 'test',
    tags: ['commerce', 'flipkart'],
    input_schema: { type: 'object', properties: {}, additionalProperties: true },
    output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
    safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
    executor: { runner: 'RepkateRunner', provider: 'flipkart', action, input_map: {}, output_map: { result: '$' } },
    is_default: true,
    enabled: true,
    ...overrides,
  };
}

// ---------------------------------------------------------------------------
// RepkateAuth unit tests
// ---------------------------------------------------------------------------

describe('RepkateAuth declarations', () => {
  it('handles a connector that needs no credential', async () => {
    const ctx = buildAuthContext(RepkateAuth.none(), undefined);
    expect(ctx.type).toBe('none');
    expect(await ctx.getHeaders()).toEqual({});
    expect(await ctx.getToken()).toBe('');
  });

  it('bearers a live oauth2 token', async () => {
    const ctx = buildAuthContext(
      RepkateAuth.oauth2({ authUrl: 'https://x.test/a', tokenUrl: 'https://x.test/t' }),
      { access_token: 'token-123', expires_at: Math.floor(Date.now() / 1000) + 3600 },
    );
    expect(ctx.type).toBe('oauth2');
    expect((await ctx.getHeaders()).Authorization).toBe('Bearer token-123');
    expect(await ctx.getToken()).toBe('token-123');
  });

  it('rejects an oauth2 credential with no access_token', () => {
    expect(() =>
      buildAuthContext(
        RepkateAuth.oauth2({ authUrl: 'https://x.test/a', tokenUrl: 'https://x.test/t' }),
        {},
      ),
    ).toThrow('missing access_token');
  });

  it('bearers a secret_text credential by its declared field name', async () => {
    const ctx = buildAuthContext(
      RepkateAuth.secretText({ name: 'api_key', displayName: 'API Key', secret: true }),
      { api_key: 'secret-key' },
    );
    expect((await ctx.getHeaders()).Authorization).toBe('Bearer secret-key');
  });

  it('encodes basic auth from its declared fields', async () => {
    const ctx = buildAuthContext(RepkateAuth.basicAuth(), { username: 'u', password: 'p' });
    expect((await ctx.getHeaders()).Authorization).toBe(`Basic ${Buffer.from('u:p').toString('base64')}`);
  });

  it('hands custom_auth props straight to the connector', async () => {
    const ctx = buildAuthContext(
      RepkateAuth.customAuth([
        { name: 'company_domain', displayName: 'Company domain' },
        { name: 'api_key', displayName: 'API key', secret: true },
      ]),
      { company_domain: 'acme', api_key: 'k' },
    );
    expect(ctx.type).toBe('custom_auth');
    expect(ctx.credentials).toEqual({ company_domain: 'acme', api_key: 'k' });
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner integration tests
// ---------------------------------------------------------------------------

describe('RepkateRunner — Flipkart', () => {
  it('dispatches to the correct handler and receives AuthContext', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor(flipkartDef('get_listing')),
      connectors({
        get_listing: async (auth, _input) => {
          captured = auth;
          return { listingId: 'prod-1' };
        },
      }),
    );

    const result = await runner.execute(
      meta('connector.flipkart.get_listing'), '1',
      { access_token: 'fk-token' },
      { sku_id: 'SKU123' },
      flipkartDef('get_listing'),
    );

    expect(captured!.type).toBe('oauth2');
    expect(result.output).toEqual({ result: { listingId: 'prod-1' } });
  });

  it('maps input via input_map', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor(flipkartDef('get_shipment', {
        executor: { runner: 'RepkateRunner', provider: 'flipkart', action: 'get_shipment', input_map: { shipment_id: 'shipmentId' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { shipment_id: { type: 'string' } }, required: ['shipment_id'] },
      })),
      connectors({ get_shipment: async (_auth, input) => { received = input; return { ok: true }; } }),
    );

    await runner.execute(
      meta('connector.flipkart.get_shipment'), '1',
      { access_token: 't' }, { shipment_id: 'SHIP-1' },
      flipkartDef('get_shipment', {
        executor: { runner: 'RepkateRunner', provider: 'flipkart', action: 'get_shipment', input_map: { shipment_id: 'shipmentId' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { shipment_id: { type: 'string' } }, required: ['shipment_id'] },
      }),
    );

    expect(received).toEqual({ shipmentId: 'SHIP-1' });
  });

  it('maps output via output_map', async () => {
    const runner = new RepkateRunner(
      registryFor(flipkartDef('dispatch_shipment', {
        executor: { runner: 'RepkateRunner', provider: 'flipkart', action: 'dispatch_shipment', input_map: { shipment_id: 'shipmentId' }, output_map: { status: 'status', message: 'message' } },
        output_schema: { type: 'object', properties: { status: { type: 'string' }, message: { type: 'string' } }, required: ['status'] },
      })),
      connectors({ dispatch_shipment: async () => ({ status: 'DISPATCHED', message: 'done' }) }),
    );

    const result = await runner.execute(
      meta('connector.flipkart.dispatch_shipment'), '1',
      { access_token: 't' }, { shipment_id: 'S-1' },
      flipkartDef('dispatch_shipment', {
        executor: { runner: 'RepkateRunner', provider: 'flipkart', action: 'dispatch_shipment', input_map: { shipment_id: 'shipmentId' }, output_map: { status: 'status', message: 'message' } },
        output_schema: { type: 'object', properties: { status: { type: 'string' }, message: { type: 'string' } }, required: ['status'] },
      }),
    );

    expect(result.output).toEqual({ status: 'DISPATCHED', message: 'done' });
  });

  it('throws MissingConnectionError when oauth connection has no credential', async () => {
    const runner = new RepkateRunner(registryFor(flipkartDef('get_listing')), connectors());
    await expect(
      runner.execute(meta('connector.flipkart.get_listing'), '1', undefined, {}, flipkartDef('get_listing')),
    ).rejects.toThrow("requires a 'oauth' connection");
  });

  it('throws when handler not registered', async () => {
    const runner = new RepkateRunner(registryFor(flipkartDef('ghost')), connectors());
    await expect(
      runner.execute(meta('connector.flipkart.ghost'), '1', { access_token: 't' }, {}, flipkartDef('ghost')),
    ).rejects.toThrow("no handler for action 'ghost'");
  });

  it('classifies errors from handlers', async () => {
    const runner = new RepkateRunner(
      registryFor(flipkartDef('get_listing')),
      connectors({ get_listing: async () => { throw new Error('Flipkart API 500: crash'); } }),
    );
    await expect(
      runner.execute(meta('connector.flipkart.get_listing'), '1', { access_token: 't' }, {}, flipkartDef('get_listing')),
    ).rejects.toThrow('Flipkart API 500');
  });

  it('classifies 4xx client errors as permanent', async () => {
    // ConnectorError('permanent') propagates through classify() unchanged.
    const { ConnectorError } = await import('../errors.js');
    const runner = new RepkateRunner(
      registryFor(flipkartDef('get_listing')),
      connectors({ get_listing: async () => { throw new ConnectorError('permanent', 'Flipkart API 404: not found'); } }),
    );
    let error: Error | null = null;
    try {
      await runner.execute(meta('connector.flipkart.get_listing'), '1', { access_token: 't' }, {}, flipkartDef('get_listing'));
    } catch (e) {
      error = e as Error;
    }
    expect(error).toBeDefined();
    expect((error as unknown as Record<string, unknown>).kind).toBe('permanent');
  });

  it('allows none connection without auth', async () => {
    const runner = new RepkateRunner(
      registryFor(flipkartDef('get_listing', { connection: 'none' })),
      connectors({ get_listing: async (_auth, _input) => ({ ok: true }) }),
    );
    const result = await runner.execute(
      meta('connector.flipkart.get_listing'), '1', undefined, {}, flipkartDef('get_listing', { connection: 'none' }),
    );
    expect(result.output).toEqual({ result: { ok: true } });
  });

  it('all 19 Flipkart actions are registered', () => {
    const names = ['search_shipments','get_shipment','generate_label','get_label','get_invoice','dispatch_shipment','cancel_shipment','generate_manifest','list_returns','get_return','approve_return','reject_return','schedule_pickup','update_listing','update_price','update_inventory','get_listing','generate_report','get_report'];
    names.forEach(a => {
      expect(flipkart.actions).toHaveProperty(a);
      expect(typeof flipkart.actions[a]).toBe('function');
    });
    expect(Object.keys(flipkart.actions).length).toBe(19);
  });

  it('rejects a provider with no custom connector installed', async () => {
    // The runner is provider-agnostic: adding a connector is a folder plus a
    // registry entry, and anything not registered must say so plainly.
    const def = flipkartDef('get_listing', {
      executor: { runner: 'RepkateRunner', provider: 'myntra', action: 'get_listing', input_map: {}, output_map: { result: '$' } },
    });
    const runner = new RepkateRunner(registryFor(def), connectors());

    await expect(
      runner.execute(meta('connector.myntra.get_listing'), '1', { access_token: 't' }, {}, def),
    ).rejects.toThrow("no custom connector for 'myntra'");
  });

  it('refuses to refresh when the declaration disables refresh', async () => {
    // Without refresh:false this would POST the refresh token somewhere; the
    // declaration is what decides, not a guess about the credential.
    const ctx = buildAuthContext(
      RepkateAuth.oauth2({ authUrl: 'https://x.test/a', tokenUrl: 'https://x.test/t', refresh: false }),
      { access_token: 'old', refresh_token: 'r', expires_at: Math.floor(Date.now() / 1000) - 10 },
    );

    await expect(ctx.getToken()).rejects.toThrow('cannot be refreshed');
  });

  it('fetches definition from registry when not passed directly', async () => {
    const def = flipkartDef('get_listing', {
      executor: { runner: 'RepkateRunner', provider: 'flipkart', action: 'get_listing', input_map: { sku_id: 'sku_id' }, output_map: { result: '$' } },
    });
    const runner = new RepkateRunner(
      registryFor(def),
      connectors({ get_listing: async () => ({ fromRegistry: true }) }),
    );
    const result = await runner.execute(
      meta('connector.flipkart.get_listing'), '1', { access_token: 't' }, { sku_id: 'X' },
    );
    expect(result.output).toEqual({ result: { fromRegistry: true } });
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — Meesho
// ---------------------------------------------------------------------------

function meeshoConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { meesho: { ...meesho, actions: { ...meesho.actions, ...overrides } } };
}

function meeshoDef(action: string, overrides: Partial<CapabilityDocument> = {}): CapabilityDefinition {
  const base = {
    capability_ref: `connector.meesho.${action}`,
    version: '1',
    provider: 'meesho',
    display_name: 'Meesho Supplier',
    provider_description: 'Meesho marketplace supplier API',
    icon_url: null,
    connection: 'credential',
    connection_specs: [{ kind: 'api_key', fields: [{ name: 'api_key', label: 'API Key', secret: true, required: true }] }],
    show_on_ui: true,
    featured: 'f1',
    display_category: 'E-Commerce',
    long_description: 'Meesho supplier integration.',
    action,
    type: 'action',
    category: 'connector',
    description: 'test',
    tags: ['commerce', 'meesho'],
    input_schema: { type: 'object', properties: {}, additionalProperties: true },
    output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
    safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
    executor: { runner: 'RepkateRunner', provider: 'meesho', action, input_map: {}, output_map: { result: '$' } },
    is_default: true,
    enabled: true,
  };
  return { ...base, ...overrides } as CapabilityDefinition;
}

describe('RepkateRunner — Meesho', () => {
  it('dispatches to the correct handler with secretText auth', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor(meeshoDef('get_product')),
      meeshoConnectors({ get_product: async (auth, _input) => { captured = auth; return { title: 'T-Shirt' }; } }),
    );

    const result = await runner.execute(
      meta('connector.meesho.get_product'), '1',
      { api_key: 'meesho-jwt-token' },
      { product_id: 'PROD-1' },
      meeshoDef('get_product'),
    );

    expect(captured!.type).toBe('secret_text');
    expect(await captured!.getHeaders()).toHaveProperty('Authorization');
    expect(result.output).toEqual({ result: { title: 'T-Shirt' } });
  });

  it('maps input for catalog operations', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor(meeshoDef('create_product', {
        executor: { runner: 'RepkateRunner', provider: 'meesho', action: 'create_product', input_map: { title: 'title', category: 'category' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { title: { type: 'string' }, category: { type: 'string' } }, required: ['title', 'category'] },
      })),
      meeshoConnectors({ create_product: async (_auth, input) => { received = input; return { product_id: 'P-99' }; } }),
    );

    await runner.execute(
      meta('connector.meesho.create_product'), '1',
      { api_key: 't' }, { title: 'New Product', category: 'Fashion' },
      meeshoDef('create_product', {
        executor: { runner: 'RepkateRunner', provider: 'meesho', action: 'create_product', input_map: { title: 'title', category: 'category' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { title: { type: 'string' }, category: { type: 'string' } }, required: ['title', 'category'] },
      }),
    );

    expect(received).toEqual({ title: 'New Product', category: 'Fashion' });
  });

  it('maps output for order operations', async () => {
    const runner = new RepkateRunner(
      registryFor(meeshoDef('get_order', {
        executor: { runner: 'RepkateRunner', provider: 'meesho', action: 'get_order', input_map: { order_id: 'order_id' }, output_map: { order_status: 'status', total: 'total_amount' } },
        output_schema: { type: 'object', properties: { order_status: { type: 'string' }, total: { type: 'number' } } },
      })),
      meeshoConnectors({ get_order: async () => ({ status: 'CONFIRMED', total_amount: 999 }) }),
    );

    const result = await runner.execute(
      meta('connector.meesho.get_order'), '1',
      { api_key: 't' }, { order_id: 'ORD-1' },
      meeshoDef('get_order', {
        executor: { runner: 'RepkateRunner', provider: 'meesho', action: 'get_order', input_map: { order_id: 'order_id' }, output_map: { order_status: 'status', total: 'total_amount' } },
        // execute() validates the definition passed HERE, not the registry one.
        output_schema: { type: 'object', properties: { order_status: { type: 'string' }, total: { type: 'number' } } },
      }),
    );

    expect(result.output).toEqual({ order_status: 'CONFIRMED', total: 999 });
  });

  it('throws MissingConnectionError when credential has no credential', async () => {
    const runner = new RepkateRunner(registryFor(meeshoDef('get_product')), meeshoConnectors());
    await expect(
      runner.execute(meta('connector.meesho.get_product'), '1', undefined, {}, meeshoDef('get_product')),
    ).rejects.toThrow("requires a 'credential' connection");
  });

  it('rejects empty credential for credential-type connector', async () => {
    const runner = new RepkateRunner(registryFor(meeshoDef('get_product')), meeshoConnectors());
    await expect(
      runner.execute(meta('connector.meesho.get_product'), '1', {}, {}, meeshoDef('get_product')),
    ).rejects.toThrow("requires a 'credential' connection");
  });

  it('classifies errors from Meesho handlers', async () => {
    const runner = new RepkateRunner(
      registryFor(meeshoDef('get_product')),
      meeshoConnectors({ get_product: async () => { throw new Error('Meesho API 500: server error'); } }),
    );
    await expect(
      runner.execute(meta('connector.meesho.get_product'), '1', { api_key: 't' }, {}, meeshoDef('get_product')),
    ).rejects.toThrow('Meesho API 500');
  });

  it('all 27 Meesho actions are registered', () => {
    const names = [
      'create_product','update_product','get_product','list_products','delete_product',
      'bulk_upload_products','upload_product_images',
      'get_inventory','update_inventory','bulk_update_inventory',
      'get_price','update_price','bulk_update_price',
      'list_orders','get_order','update_order_status','cancel_order','get_tracking',
      'list_shipments','get_shipment','generate_label','generate_manifest',
      'list_returns','get_return','update_return_status',
      'list_settlements','get_settlement',
    ];
    names.forEach(a => {
      expect(meesho.actions).toHaveProperty(a);
      expect(typeof meesho.actions[a]).toBe('function');
    });
    expect(Object.keys(meesho.actions).length).toBe(27);
  });

  it('meesho has validate probe', () => {
    expect(meesho.validate).toBeDefined();
    expect(typeof meesho.validate).toBe('function');
  });

  it('rejects a provider with no custom connector installed', async () => {
    const def = meeshoDef('get_product', {
      executor: { runner: 'RepkateRunner', provider: 'madeuplist', action: 'get_product', input_map: {}, output_map: { result: '$' } },
    });
    const runner = new RepkateRunner(registryFor(def), meeshoConnectors());
    await expect(
      runner.execute(meta('connector.madeuplist.get_product'), '1', { api_key: 't' }, {}, def),
    ).rejects.toThrow("no custom connector for 'madeuplist'");
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — Tally
// ---------------------------------------------------------------------------

function tallyConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { tally: { ...tally, actions: { ...tally.actions, ...overrides } } };
}

function tallyDef(action: string, overrides: Partial<CapabilityDocument> = {}): CapabilityDefinition {
  const base = {
    capability_ref: `connector.tally.${action}`,
    version: '1',
    provider: 'tally',
    display_name: 'Tally Prime',
    provider_description: 'Tally XML interface',
    icon_url: null,
    connection: 'credential',
    connection_specs: [{ kind: 'api_key', fields: [{ name: 'host', label: 'Tally Host', secret: false }, { name: 'port', label: 'Tally Port', secret: false }] }],
    show_on_ui: true,
    featured: 'f1',
    display_category: 'Finance & Accounting',
    long_description: 'Tally accounting integration.',
    action,
    type: 'action',
    category: 'connector',
    description: 'test',
    tags: ['finance', 'tally'],
    input_schema: { type: 'object', properties: {}, additionalProperties: true },
    output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
    safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
    executor: { runner: 'RepkateRunner', provider: 'tally', action, input_map: {}, output_map: { result: '$' } },
    is_default: true,
    enabled: true,
  };
  return { ...base, ...overrides } as CapabilityDefinition;
}

describe('RepkateRunner — Tally', () => {
  it('dispatches to the correct handler with customAuth', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor(tallyDef('list_companies')),
      tallyConnectors({ list_companies: async (auth, _input) => { captured = auth; return ['MyCo']; } }),
    );

    const result = await runner.execute(
      meta('connector.tally.list_companies'), '1',
      { host: '192.168.1.100', port: '9000' },
      {},
      tallyDef('list_companies'),
    );

    expect(captured!.type).toBe('custom_auth');
    expect(captured!.credentials).toEqual({ host: '192.168.1.100', port: '9000' });
    expect(result.output).toEqual({ result: ['MyCo'] });
  });

  it('uses default host and port when only host is provided', async () => {
    const runner = new RepkateRunner(
      registryFor(tallyDef('list_companies')),
      tallyConnectors({ list_companies: async () => ['Company1'] }),
    );

    const result = await runner.execute(
      meta('connector.tally.list_companies'), '1',
      { host: 'localhost' },  // minimal cred — port defaults to 9000
      {},
      tallyDef('list_companies'),
    );

    expect(result.output).toEqual({ result: ['Company1'] });
  });

  it('maps input for balance sheet query', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor(tallyDef('balance_sheet', {
        executor: { runner: 'RepkateRunner', provider: 'tally', action: 'balance_sheet', input_map: { from_date: 'fromDate', to_date: 'toDate', company: 'company' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { from_date: { type: 'string' }, to_date: { type: 'string' }, company: { type: 'string' } } },
      })),
      tallyConnectors({ balance_sheet: async (_auth, input) => { received = input; return '<XML>ok</XML>'; } }),
    );

    await runner.execute(
      meta('connector.tally.balance_sheet'), '1',
      { host: 'localhost' },
      { from_date: '01-04-2024', to_date: '31-03-2025', company: 'My Company' },
      tallyDef('balance_sheet', {
        executor: { runner: 'RepkateRunner', provider: 'tally', action: 'balance_sheet', input_map: { from_date: 'fromDate', to_date: 'toDate', company: 'company' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { from_date: { type: 'string' }, to_date: { type: 'string' }, company: { type: 'string' } } },
      }),
    );

    expect(received).toEqual({ fromDate: '01-04-2024', toDate: '31-03-2025', company: 'My Company' });
  });

  it('throws MissingConnectionError when no credential', async () => {
    const runner = new RepkateRunner(registryFor(tallyDef('list_companies')), tallyConnectors());
    await expect(
      runner.execute(meta('connector.tally.list_companies'), '1', undefined, {}, tallyDef('list_companies')),
    ).rejects.toThrow("requires a 'credential' connection");
  });

  it('all 21 Tally actions are registered', () => {
    const names = [
      'list_companies', 'list_ledgers', 'list_groups', 'list_stock_items',
      'list_cost_centres', 'list_voucher_types',
      'ledger_statement', 'ledger_monthly_summary',
      'group_summary', 'group_monthly_summary',
      'balance_sheet', 'profit_and_loss', 'trial_balance', 'day_book', 'cash_bank_book',
      'gst_summary', 'tds_summary',
      'receivables', 'payables',
      'stock_summary', 'stock_item_monthly_summary',
    ];
    names.forEach(a => {
      expect(tally.actions).toHaveProperty(a);
      expect(typeof tally.actions[a]).toBe('function');
    });
    expect(Object.keys(tally.actions).length).toBe(21);
  });

  it('tally has validate probe', () => {
    expect(tally.validate).toBeDefined();
    expect(typeof tally.validate).toBe('function');
  });

  it('rejects a provider with no custom connector installed', async () => {
    const def = tallyDef('balance_sheet', {
      executor: { runner: 'RepkateRunner', provider: 'bogus', action: 'balance_sheet', input_map: {}, output_map: { result: '$' } },
    });
    const runner = new RepkateRunner(registryFor(def), tallyConnectors());
    await expect(
      runner.execute(meta('connector.bogus.balance_sheet'), '1', { host: 'x' }, {}, def),
    ).rejects.toThrow("no custom connector for 'bogus'");
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — Shiprocket
// ---------------------------------------------------------------------------

function shiprocketConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { shiprocket: { ...shiprocket, actions: { ...shiprocket.actions, ...overrides } } };
}

function shiprocketDef(action: string, overrides: Partial<CapabilityDocument> = {}): CapabilityDefinition {
  const base = {
    capability_ref: `connector.shiprocket.${action}`, version: '1', provider: 'shiprocket',
    display_name: 'Shiprocket', provider_description: 'Shipping aggregator',
    icon_url: null, connection: 'credential',
    connection_specs: [{ kind: 'api_key', fields: [{ name: 'api_key', label: 'API Key', secret: true, required: true }] }],
    show_on_ui: true, featured: 'f1', display_category: 'Logistics & Shipping', long_description: 'Shiprocket shipping.',
    action, type: 'action', category: 'connector', description: 'test', tags: ['shipping'],
    input_schema: { type: 'object', properties: {}, additionalProperties: true },
    output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
    safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
    executor: { runner: 'RepkateRunner', provider: 'shiprocket', action, input_map: {}, output_map: { result: '$' } },
    is_default: true, enabled: true,
  };
  return { ...base, ...overrides } as CapabilityDefinition;
}

describe('RepkateRunner — Shiprocket', () => {
  it('dispatches with secretText auth', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor(shiprocketDef('list_orders')),
      shiprocketConnectors({ list_orders: async (auth, _input) => { captured = auth; return { data: [] }; } }),
    );
    const result = await runner.execute(
      meta('connector.shiprocket.list_orders'), '1', { api_key: 'sr-token' }, {},
      shiprocketDef('list_orders'),
    );
    expect(captured!.type).toBe('secret_text');
    expect(result.output).toEqual({ result: { data: [] } });
  });

  it('maps create_order inputs', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor(shiprocketDef('create_order', {
        executor: { runner: 'RepkateRunner', provider: 'shiprocket', action: 'create_order', input_map: { customer_name: 'name', customer_phone: 'phone' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { customer_name: { type: 'string' }, customer_phone: { type: 'string' } }, required: ['customer_name'] },
      })),
      shiprocketConnectors({ create_order: async (_a, input) => { received = input; return { shipment_id: 123 }; } }),
    );
    await runner.execute(
      meta('connector.shiprocket.create_order'), '1', { api_key: 't' },
      { customer_name: 'Test User', customer_phone: '9999999999' },
      shiprocketDef('create_order', {
        executor: { runner: 'RepkateRunner', provider: 'shiprocket', action: 'create_order', input_map: { customer_name: 'name', customer_phone: 'phone' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { customer_name: { type: 'string' }, customer_phone: { type: 'string' } }, required: ['customer_name'] },
      }),
    );
    expect(received).toEqual({ name: 'Test User', phone: '9999999999' });
  });

  it('has 15 actions and validate', () => {
    expect(Object.keys(shiprocket.actions).length).toBe(15);
    expect(shiprocket.validate).toBeDefined();
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — Delhivery
// ---------------------------------------------------------------------------

function delhiveryConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { delhivery: { ...delhivery, actions: { ...delhivery.actions, ...overrides } } };
}

function delhiveryDef(action: string, overrides: Partial<CapabilityDocument> = {}): CapabilityDefinition {
  const base = {
    capability_ref: `connector.delhivery.${action}`, version: '1', provider: 'delhivery',
    display_name: 'Delhivery', provider_description: 'Logistics platform',
    icon_url: null, connection: 'credential',
    connection_specs: [{ kind: 'api_key', fields: [{ name: 'api_key', label: 'API Key', secret: true, required: true }] }],
    show_on_ui: true, featured: 'f1', display_category: 'Logistics & Shipping', long_description: 'Delhivery logistics.',
    action, type: 'action', category: 'connector', description: 'test', tags: ['shipping'],
    input_schema: { type: 'object', properties: {}, additionalProperties: true },
    output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
    safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
    executor: { runner: 'RepkateRunner', provider: 'delhivery', action, input_map: {}, output_map: { result: '$' } },
    is_default: true, enabled: true,
  };
  return { ...base, ...overrides } as CapabilityDefinition;
}

describe('RepkateRunner — Delhivery', () => {
  it('dispatches with secretText auth', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor(delhiveryDef('track_packet')),
      delhiveryConnectors({ track_packet: async (auth, _input) => { captured = auth; return { status: 'Delivered' }; } }),
    );
    const result = await runner.execute(
      meta('connector.delhivery.track_packet'), '1', { api_key: 'dl-token' }, { waybill: 'WB001' },
      delhiveryDef('track_packet'),
    );
    expect(captured!.type).toBe('secret_text');
    expect(captured!.credentials.api_key).toBe('dl-token');
    expect(result.output).toEqual({ result: { status: 'Delivered' } });
  });

  it('maps track_multiple inputs', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor(delhiveryDef('track_multiple', {
        executor: { runner: 'RepkateRunner', provider: 'delhivery', action: 'track_multiple', input_map: { waybills: 'waybill' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { waybills: { type: 'array' } }, required: ['waybills'] },
      })),
      delhiveryConnectors({ track_multiple: async (_a, input) => { received = input; return []; } }),
    );
    await runner.execute(
      meta('connector.delhivery.track_multiple'), '1', { api_key: 't' },
      { waybills: ['WB1', 'WB2'] },
      delhiveryDef('track_multiple', {
        executor: { runner: 'RepkateRunner', provider: 'delhivery', action: 'track_multiple', input_map: { waybills: 'waybill' }, output_map: { result: '$' } },
        input_schema: { type: 'object', properties: { waybills: { type: 'array' } }, required: ['waybills'] },
      }),
    );
    expect(received).toEqual({ waybill: ['WB1', 'WB2'] });
  });

  it('has 15 actions and validate', () => {
    expect(Object.keys(delhivery.actions).length).toBe(15);
    expect(delhivery.validate).toBeDefined();
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — PhonePe
// ---------------------------------------------------------------------------

function phonepeConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { phonepe: { ...phonepe, actions: { ...phonepe.actions, ...overrides } } };
}

const PP_BASE = {
  capability_ref: 'connector.phonepe.x', version: '1', provider: 'phonepe',
  display_name: 'PhonePe', provider_description: 'Payment gateway',
  icon_url: null, connection: 'credential',
  connection_specs: [{ kind: 'api_key', fields: [{ name: 'api_key', label: 'API Key', secret: true, required: true }] }],
  show_on_ui: true, featured: 'f1', display_category: 'Payments', long_description: 'PhonePe payments.',
  type: 'action', category: 'connector', description: 'test', tags: ['payments'],
  input_schema: { type: 'object', properties: {}, additionalProperties: true },
  output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
  safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
  executor: { runner: 'RepkateRunner', provider: 'phonepe', action: '', input_map: {}, output_map: { result: '$' } },
  is_default: true, enabled: true,
};

describe('RepkateRunner — PhonePe', () => {
  it('dispatches with secretText auth', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor({ ...PP_BASE, capability_ref: 'connector.phonepe.check_status', action: 'check_status', executor: { ...PP_BASE.executor, action: 'check_status' } } as CapabilityDefinition),
      phonepeConnectors({ check_status: async (auth, _input) => { captured = auth; return { state: 'COMPLETED' }; } }),
    );
    const result = await runner.execute(
      meta('connector.phonepe.check_status'), '1', { api_key: 'pp-token' },
      { merchant_transaction_id: 'TXN001' },
      { ...PP_BASE, capability_ref: 'connector.phonepe.check_status', action: 'check_status', executor: { ...PP_BASE.executor, action: 'check_status' } } as CapabilityDefinition,
    );
    expect(captured!.type).toBe('secret_text');
    expect(result.output).toEqual({ result: { state: 'COMPLETED' } });
  });

  it('maps create_order inputs', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor({ ...PP_BASE, capability_ref: 'connector.phonepe.create_order', action: 'create_order', executor: { ...PP_BASE.executor, action: 'create_order', input_map: { amount: 'amount', merchant_transaction_id: 'merchantTransactionId' } }, input_schema: { type: 'object', properties: { amount: { type: 'number' }, merchant_transaction_id: { type: 'string' } }, required: ['amount', 'merchant_transaction_id'] } } as CapabilityDefinition),
      phonepeConnectors({ create_order: async (_a, input) => { received = input; return { success: true }; } }),
    );
    await runner.execute(
      meta('connector.phonepe.create_order'), '1', { api_key: 't' },
      { amount: 500, merchant_transaction_id: 'ORD-99' },
      { ...PP_BASE, capability_ref: 'connector.phonepe.create_order', action: 'create_order', executor: { ...PP_BASE.executor, action: 'create_order', input_map: { amount: 'amount', merchant_transaction_id: 'merchantTransactionId' } }, input_schema: { type: 'object', properties: { amount: { type: 'number' }, merchant_transaction_id: { type: 'string' } }, required: ['amount', 'merchant_transaction_id'] } } as CapabilityDefinition,
    );
    expect(received).toEqual({ amount: 500, merchantTransactionId: 'ORD-99' });
  });

  it('throws on missing credential', async () => {
    const def = { ...PP_BASE, capability_ref: 'connector.phonepe.check_status', action: 'check_status', executor: { ...PP_BASE.executor, action: 'check_status' } } as CapabilityDefinition;
    const runner = new RepkateRunner(registryFor(def), phonepeConnectors());
    await expect(
      runner.execute(meta('connector.phonepe.check_status'), '1', undefined, { merchant_transaction_id: 'X' }, def),
    ).rejects.toThrow("requires a 'credential' connection");
  });

  it('has 4 actions and validate', () => {
    expect(Object.keys(phonepe.actions).length).toBe(4);
    expect(phonepe.validate).toBeDefined();
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — Paytm
// ---------------------------------------------------------------------------

function paytmConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { paytm: { ...paytm, actions: { ...paytm.actions, ...overrides } } };
}

const PT_BASE = {
  capability_ref: 'connector.paytm.x', version: '1', provider: 'paytm',
  display_name: 'Paytm', provider_description: 'Payment gateway',
  icon_url: null, connection: 'credential',
  connection_specs: [{ kind: 'api_key', fields: [{ name: 'api_key', label: 'API Key', secret: true, required: true }] }],
  show_on_ui: true, featured: 'f1', display_category: 'Payments', long_description: 'Paytm payments.',
  type: 'action', category: 'connector', description: 'test', tags: ['payments'],
  input_schema: { type: 'object', properties: {}, additionalProperties: true },
  output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
  safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
  executor: { runner: 'RepkateRunner', provider: 'paytm', action: '', input_map: {}, output_map: { result: '$' } },
  is_default: true, enabled: true,
};

describe('RepkateRunner — Paytm', () => {
  it('dispatches with secretText auth', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor({ ...PT_BASE, capability_ref: 'connector.paytm.check_status', action: 'check_status', executor: { ...PT_BASE.executor, action: 'check_status' } } as CapabilityDefinition),
      paytmConnectors({ check_status: async (auth, _input) => { captured = auth; return { STATUS: 'TXN_SUCCESS' }; } }),
    );
    const result = await runner.execute(
      meta('connector.paytm.check_status'), '1', { api_key: 'pt-token' },
      { order_id: 'ORD-1' },
      { ...PT_BASE, capability_ref: 'connector.paytm.check_status', action: 'check_status', executor: { ...PT_BASE.executor, action: 'check_status' } } as CapabilityDefinition,
    );
    expect(captured!.type).toBe('secret_text');
    expect(result.output).toEqual({ result: { STATUS: 'TXN_SUCCESS' } });
  });

  it('maps create_transaction inputs', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor({ ...PT_BASE, capability_ref: 'connector.paytm.create_transaction', action: 'create_transaction', executor: { ...PT_BASE.executor, action: 'create_transaction', input_map: { order_id: 'orderId', amount: 'txnAmount' } }, input_schema: { type: 'object', properties: { order_id: { type: 'string' }, amount: { type: 'number' } }, required: ['order_id', 'amount'] } } as CapabilityDefinition),
      paytmConnectors({ create_transaction: async (_a, input) => { received = input; return { txnToken: 'tok' }; } }),
    );
    await runner.execute(
      meta('connector.paytm.create_transaction'), '1', { api_key: 't' },
      { order_id: 'O-1', amount: 999 },
      { ...PT_BASE, capability_ref: 'connector.paytm.create_transaction', action: 'create_transaction', executor: { ...PT_BASE.executor, action: 'create_transaction', input_map: { order_id: 'orderId', amount: 'txnAmount' } }, input_schema: { type: 'object', properties: { order_id: { type: 'string' }, amount: { type: 'number' } }, required: ['order_id', 'amount'] } } as CapabilityDefinition,
    );
    expect(received).toEqual({ orderId: 'O-1', txnAmount: 999 });
  });

  it('throws on missing credential', async () => {
    const def = { ...PT_BASE, capability_ref: 'connector.paytm.check_status', action: 'check_status', executor: { ...PT_BASE.executor, action: 'check_status' } } as CapabilityDefinition;
    const runner = new RepkateRunner(registryFor(def), paytmConnectors());
    await expect(
      runner.execute(meta('connector.paytm.check_status'), '1', undefined, { order_id: 'X' }, def),
    ).rejects.toThrow("requires a 'credential' connection");
  });

  it('has 4 actions and validate', () => {
    expect(Object.keys(paytm.actions).length).toBe(4);
    expect(paytm.validate).toBeDefined();
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — BharatPe
// ---------------------------------------------------------------------------

function bharatpeConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { bharatpe: { ...bharatpe, actions: { ...bharatpe.actions, ...overrides } } };
}

const BP_BASE = {
  capability_ref: 'connector.bharatpe.x', version: '1', provider: 'bharatpe',
  display_name: 'BharatPe', provider_description: 'Payment collection',
  icon_url: null, connection: 'credential',
  connection_specs: [{ kind: 'api_key', fields: [{ name: 'api_key', label: 'API Key', secret: true, required: true }] }],
  show_on_ui: true, featured: 'f1', display_category: 'Payments', long_description: 'BharatPe payments.',
  type: 'action', category: 'connector', description: 'test', tags: ['payments'],
  input_schema: { type: 'object', properties: {}, additionalProperties: true },
  output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
  safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
  executor: { runner: 'RepkateRunner', provider: 'bharatpe', action: '', input_map: {}, output_map: { result: '$' } },
  is_default: true, enabled: true,
};

describe('RepkateRunner — BharatPe', () => {
  it('dispatches with secretText auth', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor({ ...BP_BASE, capability_ref: 'connector.bharatpe.check_payment', action: 'check_payment', executor: { ...BP_BASE.executor, action: 'check_payment' } } as CapabilityDefinition),
      bharatpeConnectors({ check_payment: async (auth, _input) => { captured = auth; return { status: 'SUCCESS' }; } }),
    );
    const result = await runner.execute(
      meta('connector.bharatpe.check_payment'), '1', { api_key: 'bp-token' },
      { transaction_id: 'TXN-1' },
      { ...BP_BASE, capability_ref: 'connector.bharatpe.check_payment', action: 'check_payment', executor: { ...BP_BASE.executor, action: 'check_payment' } } as CapabilityDefinition,
    );
    expect(captured!.type).toBe('secret_text');
    expect(result.output).toEqual({ result: { status: 'SUCCESS' } });
  });

  it('maps create_payout inputs', async () => {
    let received: unknown = null;
    const runner = new RepkateRunner(
      registryFor({ ...BP_BASE, capability_ref: 'connector.bharatpe.create_payout', action: 'create_payout', executor: { ...BP_BASE.executor, action: 'create_payout', input_map: { amount: 'amount', account_number: 'accountNo', ifsc: 'ifscCode' } }, input_schema: { type: 'object', properties: { amount: { type: 'number' }, account_number: { type: 'string' }, ifsc: { type: 'string' } }, required: ['amount', 'account_number', 'ifsc'] } } as CapabilityDefinition),
      bharatpeConnectors({ create_payout: async (_a, input) => { received = input; return { payoutId: 'P-99' }; } }),
    );
    await runner.execute(
      meta('connector.bharatpe.create_payout'), '1', { api_key: 't' },
      { amount: 1000, account_number: '1234567890', ifsc: 'SBIN0001234' },
      { ...BP_BASE, capability_ref: 'connector.bharatpe.create_payout', action: 'create_payout', executor: { ...BP_BASE.executor, action: 'create_payout', input_map: { amount: 'amount', account_number: 'accountNo', ifsc: 'ifscCode' } }, input_schema: { type: 'object', properties: { amount: { type: 'number' }, account_number: { type: 'string' }, ifsc: { type: 'string' } }, required: ['amount', 'account_number', 'ifsc'] } } as CapabilityDefinition,
    );
    expect(received).toEqual({ amount: 1000, accountNo: '1234567890', ifscCode: 'SBIN0001234' });
  });

  it('throws on missing credential', async () => {
    const def = { ...BP_BASE, capability_ref: 'connector.bharatpe.check_payment', action: 'check_payment', executor: { ...BP_BASE.executor, action: 'check_payment' } } as CapabilityDefinition;
    const runner = new RepkateRunner(registryFor(def), bharatpeConnectors());
    await expect(
      runner.execute(meta('connector.bharatpe.check_payment'), '1', undefined, { transaction_id: 'X' }, def),
    ).rejects.toThrow("requires a 'credential' connection");
  });

  it('has 4 actions and validate', () => {
    expect(Object.keys(bharatpe.actions).length).toBe(4);
    expect(bharatpe.validate).toBeDefined();
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — GSTN (Public API, connection: none)
// ---------------------------------------------------------------------------

function gstnConnectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { gstn: { ...gstn, actions: { ...gstn.actions, ...overrides } } };
}

function gstnDef(action: string, overrides: Partial<CapabilityDocument> = {}): CapabilityDefinition {
  const base = {
    capability_ref: `connector.gstn.${action}`, version: '1', provider: 'gstn',
    display_name: 'GSTN', provider_description: 'GST public APIs',
    icon_url: null, connection: 'none', connection_specs: [],
    show_on_ui: true, featured: 'f1', display_category: 'Government & Tax', long_description: 'GST public APIs.',
    action, type: 'action', category: 'connector', description: 'test', tags: ['government'],
    input_schema: { type: 'object', properties: { gstin: { type: 'string', minLength: 15 } }, required: ['gstin'] },
    output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
    safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
    executor: { runner: 'RepkateRunner', provider: 'gstn', action, input_map: { gstin: 'gstin' }, output_map: { result: '$' } },
    is_default: true, enabled: true,
  };
  return { ...base, ...overrides } as CapabilityDefinition;
}

describe('RepkateRunner — GSTN', () => {
  it('dispatches without auth (none connection)', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor(gstnDef('verify_gstin')),
      gstnConnectors({ verify_gstin: async (auth, _input) => { captured = auth; return { status: 'Active' }; } }),
    );
    const result = await runner.execute(
      meta('connector.gstn.verify_gstin'), '1', undefined,
      { gstin: '27AABCG2207R1Z6' }, gstnDef('verify_gstin'),
    );
    expect(captured!.type).toBe('none');
    expect(result.output).toEqual({ result: { status: 'Active' } });
  });

  it('has 2 actions and validate', () => {
    expect(Object.keys(gstn.actions).length).toBe(2);
    expect(gstn.validate).toBeDefined();
  });
});

// ---------------------------------------------------------------------------
// RepkateRunner — MCA21 (Public API, connection: none)
// ---------------------------------------------------------------------------

function mca21Connectors(overrides: Record<string, ConnectorAction> = {}): Record<string, RepkateConnector> {
  return { mca21: { ...mca21, actions: { ...mca21.actions, ...overrides } } };
}

function mca21Def(action: string, overrides: Partial<CapabilityDocument> = {}): CapabilityDefinition {
  const base = {
    capability_ref: `connector.mca21.${action}`, version: '1', provider: 'mca21',
    display_name: 'MCA21', provider_description: 'Company registry',
    icon_url: null, connection: 'none', connection_specs: [],
    show_on_ui: true, featured: 'f1', display_category: 'Government & Tax', long_description: 'MCA21 public registry.',
    action, type: 'action', category: 'connector', description: 'test', tags: ['government'],
    input_schema: { type: 'object', properties: { cin: { type: 'string' } }, required: ['cin'] },
    output_schema: { type: 'object', properties: { result: {} }, required: ['result'] },
    safety: { effect: 'read', risk: 'low', requires_approval: false, supports_idempotency: false },
    executor: { runner: 'RepkateRunner', provider: 'mca21', action, input_map: { cin: 'cin' }, output_map: { result: '$' } },
    is_default: true, enabled: true,
  };
  return { ...base, ...overrides } as CapabilityDefinition;
}

describe('RepkateRunner — MCA21', () => {
  it('dispatches without auth (none connection)', async () => {
    let captured: AuthContext | null = null;
    const runner = new RepkateRunner(
      registryFor(mca21Def('company_lookup')),
      mca21Connectors({ company_lookup: async (auth, _input) => { captured = auth; return { companyName: 'TestCo' }; } }),
    );
    const result = await runner.execute(
      meta('connector.mca21.company_lookup'), '1', undefined,
      { cin: 'L74899DL1995GOI068464' }, mca21Def('company_lookup'),
    );
    expect(captured!.type).toBe('none');
    expect(result.output).toEqual({ result: { companyName: 'TestCo' } });
  });

  it('has 2 actions and validate', () => {
    expect(Object.keys(mca21.actions).length).toBe(2);
    expect(mca21.validate).toBeDefined();
  });
});

