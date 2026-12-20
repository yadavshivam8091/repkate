#!/usr/bin/env node
/**
 * Writes src/custom/registry.generated.ts from the folders that exist.
 *
 * Why generate rather than scan at runtime: Node needs `./x/index.js` while the
 * source on disk is `.ts`, so a dynamic import cannot be resolved under both the
 * build and the test toolchain. Generating static imports sidesteps that
 * entirely — and nobody has to remember to edit a list.
 *
 * Runs automatically via prebuild / pretest; `npm run generate-registry` by hand.
 */
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const CUSTOM_DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'src', 'custom');
const OUTPUT = join(CUSTOM_DIR, 'registry.generated.ts');

const folders = readdirSync(CUSTOM_DIR, { withFileTypes: true })
  .filter((entry) => entry.isDirectory())
  .map((entry) => entry.name)
  .filter((name) => existsSync(join(CUSTOM_DIR, name, 'index.ts')))
  .sort();

for (const folder of folders) {
  const source = readFileSync(join(CUSTOM_DIR, folder, 'index.ts'), 'utf8');
  if (!/^export default /m.test(source)) {
    throw new Error(`src/custom/${folder}/index.ts must default-export its connector`);
  }
}

const body = `// GENERATED FILE — do not edit.
// Written by scripts/generate-connector-registry.mjs, which runs on prebuild and
// pretest. Add a connector by creating src/custom/<provider>/index.ts; it appears
// here automatically.
import type { RepkateConnector } from './types.js';
${folders.map((f) => `import ${f} from './${f}/index.js';`).join('\n')}

export const CONNECTORS: Record<string, RepkateConnector> = Object.fromEntries(
  [${folders.join(', ')}].map((connector) => [connector.provider, connector]),
);
`;

const previous = existsSync(OUTPUT) ? readFileSync(OUTPUT, 'utf8') : '';
if (previous !== body) {
  writeFileSync(OUTPUT, body);
}
console.log(`connector registry: ${folders.length} connectors (${folders.join(', ')})`);
