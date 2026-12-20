/** Env-driven config, read once at boot. No framework — plain reads with defaults. */

function required(name: string, fallback?: string): string {
  const value = process.env[name] ?? fallback;
  if (value === undefined) {
    throw new Error(`missing required env var ${name}`);
  }
  return value;
}

function int(name: string, fallback: number): number {
  const value = process.env[name];
  return value ? Number.parseInt(value, 10) : fallback;
}

export const config = {
  port: int('PORT', 8081),

  backend: {
    baseUrl: required('BACKEND_URL', 'http://localhost:8000'),
    /** Sent OUTBOUND when this service calls the backend. */
    serviceToken: process.env.SERVICE_TOKEN ?? '',
  },

  /**
   * Required INBOUND on /v1/* — the backend's ``connector_service_token``.
   *
   * Not optional in any networked deployment: /v1/connections/test receives
   * plaintext credentials, and /v1/execute redeems a connection_id into live
   * ones. Left empty the service still starts (so local dev needs no setup) but
   * logs a loud warning, because "unset" must never look like "secured".
   */
  inboundToken: process.env.CONNECTOR_SERVICE_TOKEN ?? '',

  capabilityCacheTtlMs: int('CAPABILITY_CACHE_TTL_MS', 300_000),

  /**
   * Per-provider concurrency cap — "connector busy", not a distributed rate
   * limiter. This service is an HTTP proxy with no real CPU work, so the ceiling
   * is generous; it exists to bound memory/sockets under a runaway caller, not
   * to enforce a provider's actual quota (that stays the provider's problem).
   */
  maxConcurrentPerCapability: int('MAX_CONCURRENT_PER_CAPABILITY', 50),
} as const;
