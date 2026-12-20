import { MissingConnectionError, InvalidCapabilityDataError, classify } from '../errors.js';
import { Registry } from '../registry/registry.js';
import type { CapabilityDefinition } from '../connectors/types.js';
import { RepkateAuth, buildAuthContext } from '../custom/auth.js';
import type { ConnectorResult, RepkateConnector } from '../custom/types.js';
import type { RunMeta } from './context.js';
import { Ajv2020 } from 'ajv/dist/2020.js';

const ajv = new Ajv2020({ allErrors: true });

/**
 * Executes custom connectors — the ones Activepieces has no piece for.
 *
 * Deliberately knows nothing about any specific provider: it resolves the connector
 * by `executor.provider`, the action by `executor.action`, and applies the same
 * input/output maps the Activepieces path uses. Auth comes from the connector's
 * own declaration under `src/custom/`, so this file imports no Activepieces.
 *
 * Adding a connector is a folder under `src/custom/` plus one line in its
 * registry — nothing here changes.
 */
export class RepkateRunner {
  constructor(
    private readonly registry: Registry,
    private readonly connectors: Record<string, RepkateConnector>,
  ) {}

  async execute(
    meta: RunMeta,
    version: string,
    auth: unknown,
    input: Record<string, unknown>,
    definition?: CapabilityDefinition,
  ): Promise<ConnectorResult> {
    const def = definition ?? (await this.registry.load(meta.capability, version)).definition;

    if (def.connection !== 'none' && !hasCredential(auth)) {
      throw new MissingConnectionError(meta.capability, def.connection);
    }

    const connector = this.connectors[def.executor.provider];
    if (!connector) {
      throw new Error(`RepkateRunner: no custom connector for '${def.executor.provider}'`);
    }
    const handler = connector.actions[def.executor.action];
    if (!handler) {
      throw new Error(`RepkateRunner: no handler for action '${def.executor.action}'`);
    }

    // The catalog decides whether THIS capability needs a credential; the connector
    // decides how one is used. A public endpoint on an authenticated connector
    // is therefore not forced through that connector's auth.
    const declaration = def.connection === 'none' ? RepkateAuth.none() : connector.auth;

    const validateInput = ajv.compile(def.input_schema);
    if (!validateInput(input)) {
      throw new InvalidCapabilityDataError(meta.capability, 'input', JSON.stringify(validateInput.errors));
    }

    let raw: unknown;
    try {
      // Inside the try: a credential the declaration cannot satisfy is a verdict
      // on the credential, not a service fault.
      const context = buildAuthContext(declaration, auth);
      raw = await handler(context, mapInput(def, input));
    } catch (error) {
      throw classify(error);
    }

    const output = mapOutput(def, raw);
    const validateOutput = ajv.compile(def.output_schema);
    if (!validateOutput(output)) {
      throw new InvalidCapabilityDataError(meta.capability, 'output', JSON.stringify(validateOutput.errors));
    }
    return { output, attachments: [] };
  }
}

function hasCredential(auth: unknown): boolean {
  if (auth === undefined || auth === null) return false;
  if (typeof auth === 'object') return Object.keys(auth as object).length > 0;
  return auth !== '';
}

function mapInput(
  definition: CapabilityDefinition,
  input: Record<string, unknown>,
): Record<string, unknown> {
  const mapped: Record<string, unknown> = {};
  for (const [ours, theirs] of Object.entries(definition.executor.input_map)) {
    if (ours in input) mapped[theirs] = input[ours];
  }
  return mapped;
}

function mapOutput(definition: CapabilityDefinition, result: unknown): Record<string, unknown> {
  const output: Record<string, unknown> = {};
  for (const [ours, path] of Object.entries(definition.executor.output_map)) {
    output[ours] = readPath(result, path);
  }
  return output;
}

function readPath(value: unknown, path: string): unknown {
  if (path === '$') return value;
  return path.split('.').reduce<unknown>((current, segment) => {
    if (typeof current !== 'object' || current === null) return undefined;
    return (current as Record<string, unknown>)[segment];
  }, value);
}
