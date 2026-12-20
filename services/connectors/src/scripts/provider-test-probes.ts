/**
 * Generic HTTP probes for providers whose Activepieces piece publishes no
 * validate(). Data only — no provider-specific code anywhere else.
 *
 * A probe needs THREE things, not one. Storing only a URL forced two global
 * guesses: `Authorization: Bearer` for every provider, and "anything that isn't
 * 401 is fine". Both are wrong often enough to matter — the first rejects valid
 * credentials on providers using another scheme, the second passes junk on
 * endpoints that answer 400 to a GET. So each entry carries:
 *
 *   url       what to call
 *   auth      HOW the credential is attached (schemes differ per provider)
 *   requires  which credential fields the URL template needs
 *
 * The success rule lives in the tester and is deliberately strict:
 *   2xx        -> valid
 *   401 / 403  -> invalid
 *   everything else (400, 404, 5xx, network error, unresolved template)
 *              -> UNTESTED, never a verdict
 *
 * Adding one: pick the cheapest authenticated GET the provider offers, set the
 * scheme its docs specify, then prove it with `npm run verify-probes` — an entry
 * that does not answer 401/403 to a junk credential is not a working probe.
 */

export type ProbeAuth =
  /** Authorization: Bearer <token> */
  | { kind: 'bearer' }
  /** Authorization: Basic base64(<token>:<password>) — token as the username. */
  | { kind: 'basic'; password?: string }
  /** A provider-specific header, e.g. X-Shopify-Access-Token: <token>. */
  | { kind: 'header'; header: string; prefix?: string }
  /** A query parameter, e.g. ?api_key=<token>. */
  | { kind: 'query'; param: string };

export interface ProviderProbe {
  url: string;
  auth: ProbeAuth;
  /** Extra static headers the endpoint demands (API version pins, Accept, …). */
  headers?: Record<string, string>;
  /** Credential fields the URL template interpolates. Missing any of them means
   *  the probe cannot run — reported untested rather than guessed. */
  requires?: string[];
}

const BEARER: ProbeAuth = { kind: 'bearer' };

/**
 * Only listed once the scheme is known — from the provider's own piece (custom
 * headers) or from a verified 401/403 against a junk credential.
 *
 * Deliberately NOT listed:
 *   - providers whose piece already has validate() (it wins anyway)
 *   - GraphQL / POST-only endpoints (linear, amplitude): a GET can never
 *     authenticate there, so they answered 400 and passed everything
 *   - segment: the documented host does not answer at all
 *   - OAuth2-only providers: settled by the token exchange, never probed here
 */
export const PROVIDER_TEST_PROBES: Record<string, ProviderProbe> = {
  // ── bearer, verified to reject a junk credential with 401/403 ─────────────
  notion: {
    url: 'https://api.notion.com/v1/users/me',
    auth: BEARER,
    // Notion 400s without a pinned version, which would read as "untested".
    headers: { 'Notion-Version': '2022-06-28' },
  },
  airtable: { url: 'https://api.airtable.com/v0/meta/whoami', auth: BEARER },
  sendgrid: { url: 'https://api.sendgrid.com/v3/scopes', auth: BEARER },
  intercom: { url: 'https://api.intercom.io/me', auth: BEARER },
  monday: { url: 'https://api.monday.com/v2', auth: BEARER },
  mixpanel: { url: 'https://api.mixpanel.com/api/2.0/engage', auth: BEARER },
  twilio: { url: 'https://api.twilio.com/2010-04-01/Accounts', auth: BEARER },

  // ── scheme taken from the provider's own piece bundle ─────────────────────
  bamboohr: {
    // Basic, not Bearer: the piece sends `Authorization: Basic base64(key:x)`.
    url: 'https://api.bamboohr.com/api/gateway.php/${company_domain}/v1/employees/directory',
    auth: { kind: 'basic', password: 'x' },
    headers: { Accept: 'application/json' },
    requires: ['company_domain'],
  },
  shopify: {
    url: 'https://${shop_name}.myshopify.com/admin/api/2024-01/shop.json',
    auth: { kind: 'header', header: 'X-Shopify-Access-Token' },
    requires: ['shop_name'],
  },
  bigcommerce: {
    url: 'https://api.bigcommerce.com/stores/${store_hash}/v3/catalog/summary',
    auth: { kind: 'header', header: 'X-Auth-Token' },
    requires: ['store_hash'],
  },
  klaviyo: {
    url: 'https://a.klaviyo.com/api/lists/',
    auth: { kind: 'header', header: 'Authorization', prefix: 'Klaviyo-API-Key ' },
    headers: { revision: '2024-10-15' },
  },
  datadog: {
    url: 'https://api.datadoghq.com/api/v1/validate',
    auth: { kind: 'header', header: 'DD-API-KEY' },
  },
  mailgun: { url: 'https://api.mailgun.net/v4/domains', auth: { kind: 'basic', password: '' } },

  // ── tenant-scoped, Basic with the token as the username ───────────────────
  zendesk: {
    url: 'https://${subdomain}.zendesk.com/api/v2/users/me',
    auth: { kind: 'basic', password: '' },
    requires: ['subdomain'],
  },
  freshdesk: {
    url: 'https://${domain}.freshdesk.com/api/v2/tickets',
    auth: { kind: 'basic', password: 'X' },
    requires: ['domain'],
  },
  freshservice: {
    url: 'https://${domain}.freshservice.com/api/v2/requesters',
    auth: { kind: 'basic', password: 'X' },
    requires: ['domain'],
  },
};

/** Interpolate `${field}` from credentials. Returns null when any required
 *  field is missing — the caller must then report untested, because a URL with
 *  an unresolved placeholder still resolves to *somewhere* and would otherwise
 *  be judged as though it were the provider. */
export function resolveProbeUrl(
  probe: ProviderProbe,
  credentials: Record<string, unknown>,
): string | null {
  for (const field of probe.requires ?? []) {
    if (typeof read(credentials, field) !== 'string') return null;
  }
  const url = probe.url.replace(/\$\{(\w+)\}/g, (whole, field: string) => {
    const found = read(credentials, field);
    return typeof found === 'string' ? found : whole;
  });
  return url.includes('${') ? null : url;
}

/** Headers carrying the credential, per the probe's declared scheme. */
export function probeHeaders(probe: ProviderProbe, token: string): Record<string, string> {
  const headers: Record<string, string> = { ...(probe.headers ?? {}) };
  const auth = probe.auth;
  if (auth.kind === 'bearer') {
    headers.Authorization = `Bearer ${token}`;
  } else if (auth.kind === 'basic') {
    const encoded = Buffer.from(`${token}:${auth.password ?? ''}`).toString('base64');
    headers.Authorization = `Basic ${encoded}`;
  } else if (auth.kind === 'header') {
    headers[auth.header] = `${auth.prefix ?? ''}${token}`;
  }
  return headers;
}

/** Query-parameter schemes carry the credential in the URL instead. */
export function probeUrlWithQueryAuth(probe: ProviderProbe, url: string, token: string): string {
  if (probe.auth.kind !== 'query') return url;
  const parsed = new URL(url);
  parsed.searchParams.set(probe.auth.param, token);
  return parsed.toString();
}

function read(credentials: Record<string, unknown>, field: string): unknown {
  return credentials[field] ?? credentials[toCamelCase(field)];
}

function toCamelCase(value: string): string {
  return value.replace(/_([a-z0-9])/g, (_, letter: string) => letter.toUpperCase());
}
