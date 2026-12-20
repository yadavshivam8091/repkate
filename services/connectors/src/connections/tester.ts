import { Registry } from '../registry/registry.js';
import { buildAuthContext } from '../custom/auth.js';
import type { RepkateConnector } from '../custom/types.js';
import { activepiecesAuth, authType, camelAliased, satisfiesCustomAuth } from '../runner/auth.js';
import {
  PROVIDER_TEST_PROBES,
  probeHeaders,
  probeUrlWithQueryAuth,
  resolveProbeUrl,
} from '../scripts/provider-test-probes.js';
import type { ProviderProbe } from '../scripts/provider-test-probes.js';

export interface ConnectionTestResult {
  valid: boolean;
  /** False when the piece publishes no way to test (every OAuth2-only piece).
   *  The caller decides what an untestable credential means; this service does
   *  not pretend a credential was proven when it wasn't. */
  tested: boolean;
  error?: string;
}

interface AuthOption {
  type?: unknown;
  props?: Record<string, unknown>;
  displayName?: string;
  validate?: (context: { auth: unknown }) => Promise<{ valid: boolean; error?: string }>;
}

/** Tests one provider credential using the piece's own validate() — a real,
 *  provider-authored request (Stripe hits /v1/customers, Shopify /shop.json).
 *  When the piece publishes no validate(), falls back to a generic HTTP probe
 *  if the provider is listed in PROVIDER_TEST_PROBES. */
export class ConnectionTester {
  constructor(
    private readonly registry: Registry,
    private readonly connectors: Record<string, RepkateConnector> = {},
  ) {}

  async test(provider: string, credentials: Record<string, unknown>): Promise<ConnectionTestResult> {
    // Custom connectors first: they have no npm package, so the Activepieces
    // loader below would fail on the import rather than judge the credential.
    const connector = this.connectors[provider];
    if (connector) {
      return testConnector(connector, credentials);
    }

    const piece = await this.registry.loadProviderPiece(provider);
    const declaration = piece.auth;
    const options = (Array.isArray(declaration) ? declaration : [declaration]).filter(
      (option): option is AuthOption => option != null,
    );

    // OAuth2 credentials are settled by the token exchange that produced them, and
    // AP publishes no validate() for OAUTH2 — so there is nothing to call. Checked
    // BEFORE option selection: a piece like Gmail also offers a service-account
    // CUSTOM_AUTH, and running THAT against an access_token reports a bogus
    // "invalid service account key" for a credential that was never one.
    if ('access_token' in credentials && options.some((o) => authType(o) === 'OAUTH2')) {
      return { valid: true, tested: false };
    }

    // Everything that touches the CREDENTIAL runs inside the try: option
    // selection and auth mapping both read it, and a shape they cannot handle is
    // a verdict on the credential, not a service fault. Escaping here would
    // surface as a 502 the backend reads as "untested" — and it stores untested
    // connections. Loading the piece stays outside: that one IS a service fault.
    try {
      const option = selectOption(options, credentials);
      if (option?.validate) {
        const auth = activepiecesAuth(declaration, credentials);
        const result = await option.validate({ auth });
        return result.valid
          ? { valid: true, tested: true }
          : { valid: false, tested: true, error: result.error ?? 'provider rejected the credential' };
      }

      // Piece has no validate(). Try a generic HTTP probe if the provider is
      // in our probe map and we can derive an auth field name from its auth.
      const probe = PROVIDER_TEST_PROBES[provider];
      const authField = deriveAuthField(options);
      if (probe && authField) {
        return genericProbe(probe, authField, credentials);
      }

      return { valid: true, tested: false };
    } catch (error) {
      // A validate() that throws is a failed test, not a service fault — the
      // provider call is exactly what we asked it to make.
      return { valid: false, tested: true, error: message(error) };
    }
  }
}

/** Derive which credential field carries the bearer token.
 *  Same logic as generateCatalog's buildConnectionSpecs — matches the
 *  `authenticate.field` emitted into the catalog. */
function deriveAuthField(options: AuthOption[]): string | null {
  for (const option of options) {
    if (authType(option) === 'SECRET_TEXT') {
      return toSnakeCase(String(option.displayName ?? 'api_key'));
    }
  }
  for (const option of options) {
    if (authType(option) === 'CUSTOM_AUTH' && isRecord(option) && isRecord(option.props)) {
      for (const [key, prop] of Object.entries(option.props)) {
        if (isRecord(prop) && prop.type === 'SECRET_TEXT') {
          return toSnakeCase(key);
        }
      }
      // No secret field — use the first field overall
      const first = Object.keys(option.props)[0];
      if (first) return toSnakeCase(first);
    }
  }
  return null;
}

/**
 * Authenticated GET using the probe's DECLARED scheme.
 *
 * Verdicts are deliberately narrow. Only 2xx proves the credential works and
 * only 401/403 proves it does not; every other outcome — 400, 404, 5xx, a
 * timeout, a URL we could not finish building — means we learned nothing, and
 * saying "invalid" there would block a user holding a perfectly good key.
 */
async function genericProbe(
  probe: ProviderProbe,
  authField: string,
  credentials: Record<string, unknown>,
): Promise<ConnectionTestResult> {
  const token = credentials[authField] ?? credentials[toCamelCase(authField)];
  if (typeof token !== 'string' || !token) {
    return { valid: true, tested: false, error: `credential has no '${authField}' to test with` };
  }

  const resolved = resolveProbeUrl(probe, credentials);
  if (resolved === null) {
    // A template field is missing, so the URL would point somewhere that is not
    // this provider. Untested — never judge the credential on that response.
    return { valid: true, tested: false, error: 'probe needs a field this credential does not have' };
  }

  const url = probeUrlWithQueryAuth(probe, resolved, token);
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 10_000);

  try {
    const response = await fetch(url, {
      method: 'GET',
      headers: probeHeaders(probe, token),
      signal: controller.signal,
    });

    if (response.status === 401 || response.status === 403) {
      return { valid: false, tested: true, error: `provider rejected the credential (${response.status})` };
    }
    if (response.status >= 200 && response.status < 300) {
      return { valid: true, tested: true };
    }
    return { valid: true, tested: false, error: `probe returned ${response.status}` };
  } catch (error) {
    // Could not reach the provider: not a verdict on the credential.
    return { valid: true, tested: false, error: `probe could not run: ${message(error)}` };
  } finally {
    clearTimeout(timer);
  }
}

/** The testable option the supplied credentials actually FIT — never a fallback.
 *
 *  Running a validate() the credentials don't match answers a different question
 *  than the one asked and returns a confidently wrong "invalid", so a
 *  no-shape-match is deliberately "no option" (→ untested) instead. */
function selectOption(
  options: AuthOption[],
  credentials: Record<string, unknown>,
): AuthOption | undefined {
  const testable = options.filter((option) => typeof option.validate === 'function');
  if (!testable.length) {
    return undefined;
  }
  const aliased = camelAliased(credentials);
  const hasBasicPair = typeof aliased.username === 'string' && typeof aliased.password === 'string';
  return (
    testable.find((option) => satisfiesCustomAuth(option, aliased))
    ?? (hasBasicPair
      ? testable.find((option) => authType(option) === 'BASIC_AUTH')
      : undefined)
    ?? testable.find((option) => authType(option) === 'SECRET_TEXT')
  );
}

async function testConnector(
  connector: RepkateConnector,
  credentials: Record<string, unknown>,
): Promise<ConnectionTestResult> {
  if (!connector.validate) {
    return { valid: true, tested: false };
  }
  try {
    const auth = buildAuthContext(connector.auth, credentials);
    const result = await connector.validate({ auth });
    return result.valid
      ? { valid: true, tested: true }
      : { valid: false, tested: true, error: result.error ?? 'provider rejected the credential' };
  } catch (error) {
    return { valid: false, tested: true, error: message(error) };
  }
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function toSnakeCase(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^[_-]+|[_-]+$/g, '');
}

function toCamelCase(value: string): string {
  return value.replace(/_([a-z0-9])/g, (_, l: string) => l.toUpperCase());
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}
