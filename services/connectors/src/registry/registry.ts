import { Ajv2020, type ValidateFunction } from 'ajv/dist/2020.js';
import { config } from '../config.js';
import type { CapabilityDefinition } from '../connectors/types.js';
import {
  InvalidCapabilityDataError,
  UnknownCapabilityError,
  UnsupportedActionError,
  classify,
} from '../errors.js';

export interface PieceAction {
  auth?: unknown;
  props?: Record<string, { defaultValue?: unknown }>;
  run: (context: unknown) => Promise<unknown>;
}

export interface Piece {
  displayName?: string;
  auth?: unknown;
  actions: () => Record<string, PieceAction>;
}

export interface LoadedPiece {
  definition: CapabilityDefinition;
  action: PieceAction;
  validateInput: ValidateFunction;
  validateOutput: ValidateFunction;
}

export interface CapabilitySource {
  get(capability: string, version: string): Promise<CapabilityDefinition>;
}

export class BackendCapabilitySource implements CapabilitySource {
  constructor(
    private readonly backendUrl = config.backend.baseUrl,
    private readonly serviceToken = config.backend.serviceToken,
  ) {}

  async get(capability: string, version: string): Promise<CapabilityDefinition> {
    const url = new URL(
      `/api/internal/capabilities/${encodeURIComponent(capability)}`,
      this.backendUrl,
    );
    url.searchParams.set('version', version);

    let response: Response;
    try {
      response = await fetch(url, {
        headers: this.serviceToken ? { Authorization: `Bearer ${this.serviceToken}` } : {},
      });
    } catch (error) {
      throw classify(error);
    }

    if (response.status === 404) {
      throw new UnknownCapabilityError(`${capability}:${version}`);
    }
    if (!response.ok) {
      throw classify({ status: response.status, message: await response.text() });
    }
    return (await response.json()) as CapabilityDefinition;
  }
}

export type ModuleLoader = (provider: string) => Promise<Record<string, unknown>>;

interface CacheEntry {
  loaded: LoadedPiece;
  expiresAt: number;
}

/** Lazy, version-pinned capability cache and Activepieces action resolver. */
export class Registry {
  private readonly ajv = new Ajv2020({ allErrors: true });
  private readonly cache = new Map<string, CacheEntry>();
  private readonly pending = new Map<string, Promise<LoadedPiece>>();
  private readonly pieces = new Map<string, Promise<Piece>>();

  constructor(
    private readonly source: CapabilitySource = new BackendCapabilitySource(),
    private readonly ttlMs = config.capabilityCacheTtlMs,
    private readonly moduleLoader: ModuleLoader = loadInstalledPieceModule,
  ) {}

  async load(capability: string, version: string): Promise<LoadedPiece> {
    const key = cacheKey(capability, version);
    const cached = this.cache.get(key);
    if (cached && cached.expiresAt > Date.now()) {
      return cached.loaded;
    }

    const active = this.pending.get(key);
    if (active) {
      return active;
    }

    const request = this.loadUncached(capability, version);
    this.pending.set(key, request);
    try {
      const loaded = await request;
      this.cache.set(key, { loaded, expiresAt: Date.now() + this.ttlMs });
      return loaded;
    } finally {
      this.pending.delete(key);
    }
  }

  invalidate(capability: string, version?: string): void {
    if (version) {
      this.cache.delete(cacheKey(capability, version));
      return;
    }
    for (const key of this.cache.keys()) {
      if (key.startsWith(`${capability}:`)) {
        this.cache.delete(key);
      }
    }
  }

  private async loadUncached(capability: string, version: string): Promise<LoadedPiece> {
    const definition = await this.source.get(capability, version);
    validateIdentity(definition, capability, version);

    let validateInput: ValidateFunction;
    let validateOutput: ValidateFunction;
    try {
      validateInput = this.ajv.compile(definition.input_schema);
      validateOutput = this.ajv.compile(definition.output_schema);
    } catch (error) {
      throw new InvalidCapabilityDataError(capability, 'definition', errorMessage(error));
    }

    if (definition.executor.runner !== 'ActivepieceRunner' && definition.executor.runner !== 'RepkateRunner') {
      throw new UnsupportedActionError(
        capability,
        `runner '${definition.executor.runner}' is not installed`,
      );
    }

    if (definition.executor.runner === 'RepkateRunner') {
      // Custom runner — no ActivePieces piece to load. Return definition + validators only.
      return {
        definition,
        action: { props: function () { return {}; }, auth: undefined, run: async () => ({}) } as unknown as PieceAction,
        validateInput,
        validateOutput,
      };
    }

    const piece = await this.loadPiece(definition.executor.provider, capability);
    const action = piece.actions()[definition.executor.action];
    if (!action) {
      throw new UnsupportedActionError(
        capability,
        `action '${definition.executor.action}' not found for provider '${definition.executor.provider}'`,
      );
    }
    return {
      definition,
      action: action.auth === undefined ? { ...action, auth: piece.auth } : action,
      validateInput,
      validateOutput,
    };
  }

  /** Load a provider's piece without a capability — used by connection testing,
   *  which knows only the provider. */
  async loadProviderPiece(provider: string): Promise<Piece> {
    return this.loadPiece(provider, provider);
  }

  private async loadPiece(provider: string, capability: string): Promise<Piece> {
    let pending = this.pieces.get(provider);
    if (!pending) {
      pending = this.moduleLoader(provider).then((module) => findPiece(module, provider, capability));
      this.pieces.set(provider, pending);
    }
    return pending;
  }
}

function validateIdentity(
  definition: CapabilityDefinition,
  capability: string,
  version: string,
): void {
  if (!definition.enabled) {
    throw new UnsupportedActionError(capability, 'capability is disabled');
  }
  if (definition.capability_ref !== capability || definition.version !== version) {
    throw new InvalidCapabilityDataError(
      capability,
      'definition',
      `backend returned ${definition.capability_ref}:${definition.version}`,
    );
  }
  // The ref's LEADING segment is its category, which is not always "connector"
  // — built-ins carry their own (transform.jsonata.apply). What must hold is
  // that the ref identifies this provider and action.
  const suffix = `.${definition.provider}.${definition.action}`;
  if (!capability.endsWith(suffix)) {
    throw new InvalidCapabilityDataError(
      capability,
      'definition',
      `capability_ref must end with '${suffix}'`,
    );
  }
}

async function loadInstalledPieceModule(provider: string): Promise<Record<string, unknown>> {
  const packageName = `@activepieces/piece-${provider.replaceAll('_', '-')}`;
  try {
    return (await import(packageName)) as Record<string, unknown>;
  } catch (standardError) {
    const alternatePackageName = `@activepieces/${provider.replaceAll('_', '-')}`;
    try {
      return (await import(alternatePackageName)) as Record<string, unknown>;
    } catch {
      throw new UnsupportedActionError(
        provider,
        `installed piece '${packageName}' could not be loaded: ${errorMessage(standardError)}`,
      );
    }
  }
}

function findPiece(module: Record<string, unknown>, provider: string, capability: string): Piece {
  const candidates = Object.values(module).filter(isPiece);
  const exact = candidates.find((piece) => normalize(piece.displayName ?? '') === normalize(provider));
  const piece = exact ?? candidates[0];
  if (!piece) {
    throw new UnsupportedActionError(capability, `no Activepieces export found for '${provider}'`);
  }
  return piece;
}

function isPiece(value: unknown): value is Piece {
  return typeof value === 'object'
    && value !== null
    && 'actions' in value
    && typeof (value as Piece).actions === 'function';
}

function normalize(value: string): string {
  return value.toLowerCase().replace(/[^a-z0-9]/g, '');
}

function cacheKey(capability: string, version: string): string {
  return `${capability}:${version}`;
}

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}
