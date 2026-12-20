import { existsSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';

import { CONNECTORS } from '../custom/index.js';

/**
 * The registry in `src/custom/index.ts` is hand-written, so this reads the
 * folders that actually exist and fails if one was never registered. Forgetting
 * the entry would otherwise be silent — the connector simply would not exist at
 * runtime, and the first sign would be a failed workflow step.
 */
const CUSTOM_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'custom');

/** Folders with an `index.ts` only — a folder still being written (auth.ts and
 *  nothing else) is not a connector yet and must not fail the suite. */
function connectorFolders(): string[] {
  return readdirSync(CUSTOM_DIR, { withFileTypes: true })
    .filter((entry) => entry.isDirectory())
    .filter((entry) => existsSync(join(CUSTOM_DIR, entry.name, 'index.ts')))
    .map((entry) => entry.name)
    .sort();
}

describe('custom connector registry', () => {
  it('registers every connector folder', () => {
    expect(Object.keys(CONNECTORS).sort()).toEqual(connectorFolders());
  });

  it('keys each connector by a provider matching its folder', () => {
    // The catalog finds a connector by `executor.provider`; a mismatch here
    // makes it unreachable no matter how correct the actions are.
    for (const [key, connector] of Object.entries(CONNECTORS)) {
      expect(connector.provider).toBe(key);
      expect(Object.keys(connector.actions).length).toBeGreaterThan(0);
    }
  });
});
