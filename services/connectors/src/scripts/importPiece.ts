import { readFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import { config } from '../config.js';
import type { CapabilityDocument } from '../connectors/types.js';

const file = process.argv[2];
if (!file) {
  throw new Error('usage: npm run import-piece -- <capability.json>');
}

const definition = JSON.parse(await readFile(resolve(file), 'utf8')) as CapabilityDocument;
await verifyInstalledAction(definition);

const response = await fetch(
  `${config.backend.baseUrl}/api/internal/capabilities/${encodeURIComponent(definition.capability_ref)}`,
  {
    method: 'PUT',
    headers: {
      'Content-Type': 'application/json',
      ...(config.backend.serviceToken
        ? { Authorization: `Bearer ${config.backend.serviceToken}` }
        : {}),
    },
    body: JSON.stringify(definition),
  },
);

if (!response.ok) {
  throw new Error(`capability import failed (${response.status}): ${await response.text()}`);
}

process.stdout.write(`${JSON.stringify(await response.json(), null, 2)}\n`);

async function verifyInstalledAction(value: CapabilityDocument): Promise<void> {
  if (value.executor.runner !== 'ActivepieceRunner') {
    return;
  }
  const provider = value.executor.provider;
  const packageName = `@activepieces/piece-${provider.replaceAll('_', '-')}`;
  const module = await import(packageName) as Record<string, unknown>;
  const piece = Object.values(module).find((candidate) => (
    typeof candidate === 'object'
      && candidate !== null
      && 'actions' in candidate
      && typeof (candidate as { actions?: unknown }).actions === 'function'
  )) as { actions: () => Record<string, unknown> } | undefined;

  if (!piece?.actions()[value.executor.action]) {
    throw new Error(
      `action '${value.executor.action}' is not installed in '${packageName}'`,
    );
  }
}
