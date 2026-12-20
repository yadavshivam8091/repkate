import { InvalidCapabilityDataError, MissingConnectionError, classify } from '../errors.js';
import { Registry } from '../registry/registry.js';
import type { CapabilityDefinition } from '../connectors/types.js';
import { activepiecesAuth } from './auth.js';
import { buildContext, type PendingAttachment, type RunMeta } from './context.js';

export interface ExecuteResult {
  output: Record<string, unknown>;
  attachments: PendingAttachment[];
}

/** Executes one canonical capability through its lazily resolved Activepieces action. */
export class ActivepieceRunner {
  constructor(private readonly registry: Registry) {}

  async execute(
    meta: RunMeta,
    version: string,
    auth: unknown,
    input: Record<string, unknown>,
  ): Promise<ExecuteResult> {
    const loaded = await this.registry.load(meta.capability, version);
    if (loaded.definition.connection !== 'none' && !hasCredential(auth)) {
      throw new MissingConnectionError(meta.capability, loaded.definition.connection);
    }
    if (!loaded.validateInput(input)) {
      throw new InvalidCapabilityDataError(
        meta.capability,
        'input',
        this.registryErrors(loaded.validateInput.errors),
      );
    }

    const propsValue = mapInput(loaded.definition, loaded.action.props, input);
    const { context, attachments } = buildContext(
      meta,
      activepiecesAuth(loaded.action.auth, auth),
      propsValue,
    );

    let raw: unknown;
    try {
      raw = await loaded.action.run(context);
    } catch (error) {
      throw classify(error);
    }

    const output = mapOutput(loaded.definition, raw);
    if (!loaded.validateOutput(output)) {
      throw new InvalidCapabilityDataError(
        meta.capability,
        'output',
        this.registryErrors(loaded.validateOutput.errors),
      );
    }
    return { output, attachments };
  }

  private registryErrors(errors: unknown): string {
    return errors ? JSON.stringify(errors) : 'schema validation failed';
  }
}

/** A resolved credential is any non-empty value; `{}` back from the vault means
 *  nothing was actually redeemed, which the piece cannot authenticate with. */
function hasCredential(auth: unknown): boolean {
  if (auth === undefined || auth === null) {
    return false;
  }
  if (typeof auth === 'object' && !Array.isArray(auth)) {
    return Object.keys(auth as Record<string, unknown>).length > 0;
  }
  return auth !== '';
}

function mapInput(
  definition: CapabilityDefinition,
  props: Record<string, { defaultValue?: unknown }> | undefined,
  input: Record<string, unknown>,
): Record<string, unknown> {
  const mapped: Record<string, unknown> = {};
  for (const [name, prop] of Object.entries(props ?? {})) {
    if (prop.defaultValue !== undefined) {
      mapped[name] = prop.defaultValue;
    }
  }
  for (const [ours, theirs] of Object.entries(definition.executor.input_map)) {
    if (ours in input) {
      mapped[theirs] = input[ours];
    }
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
  if (path === '$') {
    return value;
  }
  return path.split('.').reduce<unknown>((current, segment) => {
    if (typeof current !== 'object' || current === null) {
      return undefined;
    }
    return (current as Record<string, unknown>)[segment];
  }, value);
}

