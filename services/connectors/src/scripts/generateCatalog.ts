import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve } from 'node:path';
import type {
  CapabilityDocument,
  ConnectionSpec,
  SafetyInfo,
} from '../connectors/types.js';
import {
  PROVIDER_CATEGORIES,
  PROVIDER_LONG_DESCRIPTIONS,
} from './provider-categories.js';

// ---------------------------------------------------------------------------
// Known auth type discriminators from the ActivePieces framework.
// ---------------------------------------------------------------------------
const KNOWN_AUTH_TYPES = new Set([
  'OAUTH2',
  'SECRET_TEXT',
  'CUSTOM_AUTH',
  'BASIC_AUTH',
  'NONE',
]);

// ---------------------------------------------------------------------------
// Internal type aliases – relaxed because we deal with raw imports.
// ---------------------------------------------------------------------------
interface Property {
  type?: string;
  displayName?: string;
  description?: string;
  required?: boolean;
  defaultValue?: unknown;
  properties?: Record<string, Property>;
  options?: { options?: Array<{ value?: unknown }> };
}

interface OutputField {
  key?: string;
  label?: string;
  format?: string;
  dynamicKey?: boolean;
  children?: OutputField[];
  listItems?: OutputField[];
}

interface PieceAction {
  name?: string;
  displayName?: string;
  description?: string;
  props?: Record<string, Property>;
  requireAuth?: boolean;
  audience?: string;
  outputSchema?: { fields?: OutputField[] };
  type?: string;
}

interface AuthObjectBase {
  type: string;
  displayName?: string;
  description?: string;
  required?: boolean;
}

interface OAuth2Auth extends AuthObjectBase {
  type: 'OAUTH2';
  authUrl?: string;
  tokenUrl?: string;
  scope?: string[];
  refresh?: boolean;
}

interface SecretTextAuth extends AuthObjectBase {
  type: 'SECRET_TEXT';
}

interface CustomAuth extends AuthObjectBase {
  type: 'CUSTOM_AUTH';
  props?: Record<string, Property>;
}

interface BasicAuth extends AuthObjectBase {
  type: 'BASIC_AUTH';
}

type AuthObject = OAuth2Auth | SecretTextAuth | CustomAuth | BasicAuth | AuthObjectBase;

type PieceAuth = AuthObject[] | AuthObject | undefined;

interface PieceModule {
  displayName?: string;
  description?: string;
  logoUrl?: string;
  categories?: string[];
  auth?: PieceAuth;
  actions: () => Record<string, PieceAction>;
  triggers?: () => Record<string, PieceAction>;
}

// ---------------------------------------------------------------------------
// Constants
// ---------------------------------------------------------------------------
const root = process.cwd();
const outputDirectory = resolve(root, 'catalog-json');

// ---------------------------------------------------------------------------
// Utility
// ---------------------------------------------------------------------------
function snakeCase(value: string): string {
  return value
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .toLowerCase()
    .replace(/[^a-z0-9_-]+/g, '_')
    .replace(/^[_-]+|[_-]+$/g, '');
}

function identifier(raw: string): string {
  let result = raw
    .replace(/([a-z0-9])([A-Z])/g, '$1_$2')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '_')
    .replace(/^[_-]+|[_-]+$/g, '');
  if (result && /^\d/.test(result)) result = '_' + result;
  return result || 'unnamed';
}

function providerFromPackage(packageName: string): string {
  const prefix = '@activepieces/piece-';
  const raw = packageName.startsWith(prefix)
    ? packageName.slice(prefix.length)
    : packageName.slice('@activepieces/'.length);
  return identifier(raw);
}

function ensureLowerSnake(value: string): string {
  return snakeCase(value)
    .toLowerCase()
    .replace(/^[^a-z0-9]+/, '')
    .replace(/[^a-z0-9_-]+/g, '_');
}

// ---------------------------------------------------------------------------
// Auth helpers
// ---------------------------------------------------------------------------

/** Normalise piece.auth into an always-array of auth alternatives. */
function authAlternatives(auth: PieceAuth): AuthObject[] {
  if (!auth) return [];
  if (Array.isArray(auth)) return auth;
  return [auth];
}

/** Which string value for the `connection` field. */
function connectionKind(auth: PieceAuth): string {
  const alts = authAlternatives(auth);
  if (alts.length === 0) return 'none';
  if (alts.some((a) => a.type === 'OAUTH2')) return 'oauth';
  const requiresCred = alts.some(
    (a) => !KNOWN_AUTH_TYPES.has(a.type) || a.type === 'SECRET_TEXT' || a.type === 'CUSTOM_AUTH' || a.type === 'BASIC_AUTH',
  );
  const hasCredential =
    (alts as AuthObject[]).some((a) => a.type !== 'NONE' && a.type !== 'OIDC');
  return requiresCred || hasCredential ? 'credential' : 'none';
}

function buildConnectionSpecs(auth: PieceAuth): ConnectionSpec[] {
  const alts = authAlternatives(auth);
  const specs: ConnectionSpec[] = [];

  for (const alt of alts) {
    if (alt.type === 'OAUTH2') {
      const oa = alt as OAuth2Auth;
      specs.push({
        kind: 'oauth2',
        oauth: {
          auth_url: oa.authUrl ?? '',
          token_url: oa.tokenUrl ?? '',
          scopes: oa.scope ?? [],
          refresh: oa.refresh ?? true,
        },
      });
    } else if (alt.type === 'SECRET_TEXT') {
      const name = snakeCase(alt.displayName ?? 'api_key');
      specs.push({
        kind: 'api_key',
        fields: [
          {
            name,
            label: alt.displayName ?? 'API Key',
            secret: true,
            required: true,
          },
        ],
        authenticate: { kind: 'bearer', field: name },
      });
    } else if (alt.type === 'CUSTOM_AUTH') {
      const ca = alt as CustomAuth;
      const fields = Object.entries(ca.props ?? {}).map(([propKey, prop]) => ({
        name: snakeCase(propKey),
        label: prop.displayName ?? propKey,
        secret: prop.type === 'SECRET_TEXT',
        required: prop.required === true,
      }));
      if (fields.length > 0) {
        // Use the first secret field as the bearer token field, or first field overall
        const authField = fields.find((f) => f.secret) ?? fields[0];
        specs.push({
          kind: 'api_key',
          fields,
          authenticate: { kind: 'bearer', field: authField.name },
        });
      }
    } else if (alt.type === 'BASIC_AUTH') {
      specs.push({
        kind: 'basic',
        fields: [
          { name: 'username', label: 'Username', secret: false, required: true },
          { name: 'password', label: 'Password', secret: true, required: true },
        ],
        authenticate: {
          kind: 'basic',
          username_field: 'username',
          password_field: 'password',
        },
      });
    } else if (alt.type === 'NONE') {
      // no spec needed
    } else {
      // Unmappable (OIDC, etc.) → skip, causes enabled: false
    }
  }

  return specs;
}

// ---------------------------------------------------------------------------
// Safety heuristics
// ---------------------------------------------------------------------------
const WRITE_ACTIONS = new Set([
  'create', 'send', 'update', 'delete', 'remove', 'add', 'post',
  'insert', 'upload', 'publish', 'make', 'generate', 'cancel',
  'close', 'modify', 'change', 'adjust', 'set', 'schedule',
  'approve', 'reject', 'archive', 'complete', 'resolve',
  'reply', 'draft', 'compose', 'request', 'register', 'install',
  'pay', 'refund', 'charge', 'deploy', 'execute', 'run',
  'sync', 'import', 'export', 'save', 'merge', 'split',
]);

function safetyEffect(actionName: string): 'read' | 'write' {
  const lowered = actionName.toLowerCase().replace(/[_-]/g, ' ');
  const firstWord = lowered.split(' ')[0];
  return WRITE_ACTIONS.has(firstWord) ? 'write' : 'read';
}

function buildTags(piece: PieceModule, provider: string): string[] {
  return [...((piece.categories ?? []).map((c) => c.toLowerCase())), provider];
}

// ---------------------------------------------------------------------------
// Input / Output mapping (mostly unchanged from original)
// ---------------------------------------------------------------------------
function buildInput(props: Record<string, Property>): {
  schema: Record<string, unknown>;
  inputMap: Record<string, string>;
} {
  const properties: Record<string, unknown> = {};
  const required: string[] = [];
  const inputMap: Record<string, string> = {};

  for (const [providerName, prop] of Object.entries(props)) {
    if (prop.type === 'MARKDOWN') continue;
    const name = identifier(providerName);
    properties[name] = propertySchema(prop);
    inputMap[name] = providerName;
    if (prop.required === true && prop.defaultValue === undefined) {
      required.push(name);
    }
  }

  return {
    schema: {
      type: 'object',
      properties,
      ...(required.length > 0 ? { required } : {}),
    },
    inputMap,
  };
}

function propertySchema(prop: Property): Record<string, unknown> {
  let schema: Record<string, unknown>;
  switch (prop.type) {
    case 'SHORT_TEXT':
    case 'LONG_TEXT':
      schema = { type: 'string', ...(prop.required ? { minLength: 1 } : {}) };
      break;
    case 'NUMBER':
      schema = { type: 'number' };
      break;
    case 'CHECKBOX':
      schema = { type: 'boolean' };
      break;
    case 'DATE_TIME':
      schema = { type: 'string' };
      break;
    case 'FILE':
    case 'OBJECT':
      schema = { type: 'object', additionalProperties: true };
      break;
    case 'ARRAY':
      schema = {
        type: 'array',
        items: prop.properties ? objectSchema(prop.properties) : {},
      };
      break;
    case 'MULTI_SELECT_DROPDOWN':
    case 'STATIC_MULTI_SELECT_DROPDOWN':
      schema = { type: 'array', items: optionSchema(prop) };
      break;
    case 'STATIC_DROPDOWN':
      schema = optionSchema(prop);
      break;
    default:
      schema = {};
  }

  const description = prop.description ?? prop.displayName;
  return description ? { ...schema, description } : schema;
}

function objectSchema(properties: Record<string, Property>): Record<string, unknown> {
  const nested: Record<string, unknown> = {};
  const required: string[] = [];
  for (const [name, prop] of Object.entries(properties)) {
    nested[name] = propertySchema(prop);
    if (prop.required === true && prop.defaultValue === undefined) {
      required.push(name);
    }
  }
  return {
    type: 'object',
    properties: nested,
    ...(required.length > 0 ? { required } : {}),
  };
}

function optionSchema(prop: Property): Record<string, unknown> {
  const values = prop.options?.options
    ?.map((option) => option.value)
    .filter((value): value is string | number | boolean => (
      typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'
    ));
  if (!values || values.length === 0) return {};
  const types = new Set(values.map((v) => typeof v));
  return types.size === 1 ? { type: [...types][0], enum: values } : { enum: values };
}

function buildOutput(fields: OutputField[] | undefined): {
  schema: Record<string, unknown>;
  outputMap: Record<string, string>;
} {
  if (!fields || fields.length === 0) {
    return {
      schema: {
        type: 'object',
        properties: { result: {} },
        required: ['result'],
      },
      outputMap: { result: '$' },
    };
  }

  const properties: Record<string, unknown> = {};
  const outputMap: Record<string, string> = {};
  for (const field of fields) {
    if (!field.key) continue;
    const name = identifier(field.key);
    properties[name] = outputFieldSchema(field);
    outputMap[name] = field.key;
  }
  return { schema: { type: 'object', properties }, outputMap };
}

function outputFieldSchema(field: OutputField): Record<string, unknown> {
  let schema: Record<string, unknown>;
  if (field.listItems) {
    schema = { type: 'array', items: outputObjectSchema(field.listItems) };
  } else if (field.children) {
    schema = outputObjectSchema(field.children);
  } else if (field.dynamicKey) {
    schema = { type: 'object', additionalProperties: true };
  } else if (field.format === 'number') {
    schema = { type: 'number' };
  } else if (field.format === 'boolean') {
    schema = { type: 'boolean' };
  } else if (field.format === 'datetime') {
    schema = { type: 'string' };
  } else if (field.format === 'date') {
    schema = { type: 'string' };
  } else if (field.format === 'email' || field.format === 'url') {
    schema = { type: 'string' };
  } else {
    schema = {};
  }
  return field.label ? { ...schema, description: field.label } : schema;
}

function outputObjectSchema(fields: OutputField[]): Record<string, unknown> {
  const properties: Record<string, unknown> = {};
  for (const field of fields) {
    if (field.key) properties[field.key] = outputFieldSchema(field);
  }
  return { type: 'object', properties };
}

// ---------------------------------------------------------------------------
// Main
// ---------------------------------------------------------------------------
const packageJson = JSON.parse(await readFile(resolve(root, 'package.json'), 'utf8')) as {
  dependencies?: Record<string, string>;
};

const installedPackages = Object.keys(packageJson.dependencies ?? {})
  .filter((name) => name.startsWith('@activepieces/piece-') || name === '@activepieces/cashfree-payments')
  .sort();

const packagesByProvider = new Map<string, string>();
for (const packageName of installedPackages) {
  const provider = providerFromPackage(packageName);
  const current = packagesByProvider.get(provider);
  if (!current || packageName.startsWith('@activepieces/piece-')) {
    packagesByProvider.set(provider, packageName);
  }
}
const packages = [...packagesByProvider.values()].sort();

await mkdir(outputDirectory, { recursive: true });

let totalFiles = 0;
let actionCount = 0;
let triggerCount = 0;
const connectionKindCounts: Record<string, number> = {};
const emptySpecsProviders: string[] = [];

// ---------------------------------------------------------------------------
// Deduplicate action/trigger names within a piece
// ---------------------------------------------------------------------------
function uniqueCapabilityName(rawKey: string, audience: string | undefined, used: Set<string>): string {
  const base = ensureLowerSnake(rawKey);
  let value = base;
  if (used.has(value)) {
    value = `${base}_${ensureLowerSnake(audience ?? 'alternate')}`;
  }
  let suffix = 2;
  while (used.has(value)) {
    value = `${base}_${suffix}`;
    suffix += 1;
  }
  used.add(value);
  return value;
}

// ---------------------------------------------------------------------------
// Produce a capability document per action/trigger
// ---------------------------------------------------------------------------
for (const packageName of packages) {
  // eslint-disable-next-line no-await-in-loop
  const module = (await import(packageName)) as Record<string, unknown>;
  const piece = Object.values(module).find(
    (v): v is PieceModule =>
      typeof v === 'object' && v !== null && 'actions' in v && typeof (v as PieceModule).actions === 'function',
  );
  if (!piece) {
    throw new Error(`no Activepieces export found in '${packageName}'`);
  }

  const provider = providerFromPackage(packageName);
  const auth = piece.auth as PieceAuth;
  const connection = connectionKind(auth);
  const connectionSpecs = buildConnectionSpecs(auth);
  const enabled = connectionSpecs.length > 0 || authAlternatives(auth).length === 0;
  const displayName = piece.displayName ?? provider;
  const providerDescription = piece.description ?? '';

  connectionKindCounts[connection] = (connectionKindCounts[connection] ?? 0) + 1;
  if (connectionSpecs.length === 0 && authAlternatives(auth).length > 0) {
    emptySpecsProviders.push(provider);
  }

  // --------------- actions ---------------
  const actionEntries = Object.entries(piece.actions()).sort(([a], [b]) => a.localeCompare(b));
  const usedActionNames = new Set<string>();

  for (const [executorAction, action] of actionEntries) {
    const actionName = uniqueCapabilityName(executorAction, action.audience, usedActionNames);
    const capabilityRef = `connector.${provider}.${actionName}`;
    const { schema: inputSchema, inputMap } = buildInput(action.props ?? {});
    const { schema: outputSchema, outputMap } = buildOutput(action.outputSchema?.fields);

    const definition: CapabilityDocument = {
      // (P) fields
      provider,
      display_name: displayName,
      provider_description: providerDescription,
      icon_url: null,
      connection,
      connection_specs: connectionSpecs,
      show_on_ui: true,
      featured: 'f3',
      display_category: PROVIDER_CATEGORIES[provider] ?? 'Other',
      long_description: PROVIDER_LONG_DESCRIPTIONS[provider] ?? `Integrate ${displayName} into your workflows.`,

      // (A) fields
      capability_ref: capabilityRef,
      version: '1',
      action: actionName,
      type: 'action',
      category: 'connector',
      description: action.description ?? action.displayName ?? '',
      tags: buildTags(piece, provider),
      input_schema: inputSchema,
      output_schema: outputSchema,
      safety: {
        effect: safetyEffect(actionName),
        risk: 'low',
        requires_approval: false,
        supports_idempotency: false,
      } as SafetyInfo,
      executor: {
        runner: 'ActivepieceRunner',
        provider,
        action: executorAction,
        input_map: inputMap,
        output_map: outputMap,
      },
      is_default: true,
      enabled,
    };

    await writeFile(
      resolve(outputDirectory, `${capabilityRef}.json`),
      `${JSON.stringify(definition, null, 2)}\n`,
      'utf8',
    );
    totalFiles += 1;
    actionCount += 1;
  }

  // --------------- triggers ---------------
  if (typeof piece.triggers === 'function') {
    const triggerEntries = Object.entries(piece.triggers()).sort(([a], [b]) => a.localeCompare(b));
    const usedTriggerNames = new Set<string>();

    for (const [executorTrigger, trigger] of triggerEntries) {
      const triggerName = uniqueCapabilityName(executorTrigger, undefined, usedTriggerNames);
      const capabilityRef = `connector.${provider}.${triggerName}`;
      const { schema: inputSchema, inputMap } = buildInput(trigger.props ?? {});
      const { schema: outputSchema, outputMap } = buildOutput(trigger.outputSchema?.fields);

      // Safety for triggers: heuristic based on name
      const trigEffect = safetyEffect(triggerName);

      const definition: CapabilityDocument = {
        // (P) fields
        provider,
        display_name: displayName,
        provider_description: providerDescription,
        icon_url: null,
        connection,
        connection_specs: connectionSpecs,
        show_on_ui: true,
        featured: 'f3',
        display_category: PROVIDER_CATEGORIES[provider] ?? 'Other',
        long_description: PROVIDER_LONG_DESCRIPTIONS[provider] ?? `Integrate ${displayName} into your workflows.`,

        // (A) fields
        capability_ref: capabilityRef,
        version: '1',
        action: triggerName,
        type: 'trigger',
        category: 'connector',
        description: trigger.description ?? trigger.displayName ?? '',
        tags: buildTags(piece, provider),
        input_schema: inputSchema,
        output_schema: outputSchema,
        safety: {
          effect: trigEffect,
          risk: 'low',
          requires_approval: false,
          supports_idempotency: false,
        } as SafetyInfo,
        executor: {
          runner: 'ActivepieceRunner',
          provider,
          action: executorTrigger,
          input_map: inputMap,
          output_map: outputMap,
          trigger_type: trigger.type,
        },
        is_default: true,
        enabled,
      };

      await writeFile(
        resolve(outputDirectory, `${capabilityRef}.json`),
        `${JSON.stringify(definition, null, 2)}\n`,
        'utf8',
      );
      totalFiles += 1;
      triggerCount += 1;
    }
  }
}

// ---------------------------------------------------------------------------
// Summary
// ---------------------------------------------------------------------------
process.stdout.write(
  `Generated ${totalFiles} catalog files (${actionCount} actions, ${triggerCount} triggers) `
  + `from ${packages.length} unique pieces (${installedPackages.length} installed packages).\n`,
);
process.stdout.write(`Connection kinds: ${JSON.stringify(connectionKindCounts)}\n`);
if (emptySpecsProviders.length > 0) {
  process.stdout.write(
    `Providers with empty connection_specs (unmappable auth): ${emptySpecsProviders.join(', ')}\n`,
  );
}
process.stdout.write(
  `Safety heuristic: 'write' for actions starting with: ${[...WRITE_ACTIONS].join(', ')}\n`,
);
