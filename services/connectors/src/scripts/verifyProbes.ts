/**
 * Proves every entry in PROVIDER_TEST_PROBES is a working probe.
 *
 * The check: send a junk credential. A real probe answers 401/403. Anything
 * else means the entry cannot distinguish a bad credential from a good one, so
 * it must be fixed or removed — that is exactly how `linear`, `amplitude` and
 * `segment` were shipping "valid" for everything.
 *
 * This does NOT prove a VALID credential passes — only a real key can show that
 * the scheme is right. It catches the failure mode that silently lies.
 *
 * Tenant-scoped probes (those with `requires`) are checked more weakly: a junk
 * tenant makes the URL point at a host that does not exist, so the most that
 * can be asserted is that junk never returns 2xx.
 *
 *   npm run verify-probes
 */
import {
  PROVIDER_TEST_PROBES,
  probeHeaders,
  probeUrlWithQueryAuth,
  resolveProbeUrl,
} from './provider-test-probes.js';

const JUNK = 'repkate-probe-verification-invalid-credential';

async function main(): Promise<void> {
  const bad: string[] = [];

  for (const [provider, probe] of Object.entries(PROVIDER_TEST_PROBES)) {
    // Junk values for template fields too — we are testing the endpoint's
    // rejection behaviour, not the tenant.
    const credentials = Object.fromEntries((probe.requires ?? []).map((f) => [f, JUNK]));
    const resolved = resolveProbeUrl(probe, credentials);
    if (resolved === null) {
      console.log(`✗ ${provider.padEnd(14)} template could not be resolved`);
      bad.push(provider);
      continue;
    }

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 15_000);
    try {
      const response = await fetch(probeUrlWithQueryAuth(probe, resolved, JUNK), {
        method: 'GET',
        headers: probeHeaders(probe, JUNK),
        signal: controller.signal,
      });
      // Tenant-scoped probes cannot be verified this way: a junk tenant means
      // the host/path genuinely does not exist, so 404 is correct and expected.
      // For those the only thing to prove is that junk never comes back 2xx.
      const tenantScoped = (probe.requires ?? []).length > 0;
      const ok = tenantScoped
        ? response.status < 200 || response.status >= 300
        : response.status === 401 || response.status === 403;
      const note = tenantScoped && ok && response.status !== 401 ? ' (tenant-scoped: not 2xx)' : '';
      console.log(`${ok ? '✓' : '✗'} ${provider.padEnd(14)} HTTP ${response.status}${note}`);
      if (!ok) bad.push(provider);
    } catch (error) {
      console.log(`✗ ${provider.padEnd(14)} ${(error as Error).message.slice(0, 60)}`);
      bad.push(provider);
    } finally {
      clearTimeout(timer);
    }
  }

  const total = Object.keys(PROVIDER_TEST_PROBES).length;
  console.log(`\n${total - bad.length}/${total} probes reject a junk credential`);
  if (bad.length) {
    console.log(`needs attention: ${bad.join(', ')}`);
    process.exitCode = 1;
  }
}

await main();
