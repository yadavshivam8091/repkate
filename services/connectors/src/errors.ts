import type { ExecutorErrorKind } from './types.js';

/**
 * The one place a thrown error becomes the executor contract's {kind, message}.
 * A piece just throws a plain Error — AP gives us no structure at all here — so
 * everything below is our own judgment call, and it must stay consistent with
 * the engine's ExecutorErrors (repkate-workflow-execution-engine) since both
 * sides classify the same shape.
 */
export class ConnectorError extends Error {
  constructor(
    public readonly kind: ExecutorErrorKind,
    message: string,
    public readonly retryAfterSec?: number,
  ) {
    super(message);
    this.name = 'ConnectorError';
  }
}

/** Thrown deliberately at the registry/wrapper boundary — always classified as such below. */
export class UnknownCapabilityError extends ConnectorError {
  constructor(capability: string) {
    super('permanent', `unknown capability: ${capability}`);
  }
}

export class UnsupportedActionError extends ConnectorError {
  constructor(capability: string, reason: string) {
    super('permanent', `capability '${capability}' is not supported here: ${reason}`);
  }
}

export class InvalidCapabilityDataError extends ConnectorError {
  constructor(capability: string, where: 'input' | 'output' | 'definition', reason: string) {
    super('permanent', `invalid ${where} for capability '${capability}': ${reason}`);
  }
}

/**
 * The capability declares a connection but the caller supplied no credential.
 *
 * Caught BEFORE the piece runs: without this the piece dereferences an undefined
 * `context.auth` and throws a bare TypeError, which `classify` can only read as
 * transient — so the engine would retry a call that can never succeed.
 */
export class MissingConnectionError extends ConnectorError {
  constructor(capability: string, connection: string) {
    super(
      'permanent',
      `capability '${capability}' requires a '${connection}' connection but no connection_id was supplied`,
    );
  }
}

/**
 * Turn whatever a piece (or our own code) threw into a classified error.
 * A 429 or an explicit rate-limit signal is the one case worth inspecting for a
 * retry interval — everything else is a plain judgment call between "retrying
 * cannot help" (permanent) and "worth trying again" (transient, the safer
 * default when nothing tells us otherwise).
 */
export function classify(error: unknown): ConnectorError {
  if (error instanceof ConnectorError) {
    return error;
  }

  const status = extractStatus(error);
  const message = extractMessage(error);

  if (status === 429) {
    return new ConnectorError('rate_limited', message, extractRetryAfterSec(error));
  }
  if (status !== undefined && status >= 400 && status < 500) {
    // A caller-side mistake (bad input, revoked auth, missing scope) — retrying
    // the identical request cannot fix it.
    return new ConnectorError('permanent', message);
  }
  // 5xx, network errors, and anything unrecognised default to transient: a
  // retry is cheap, and calling an unexpected failure permanent risks killing
  // a run over what was really a blip.
  return new ConnectorError('transient', message);
}

function extractMessage(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  if (typeof error === 'object' && error !== null && 'message' in error) {
    const message = (error as { message?: unknown }).message;
    if (typeof message === 'string') {
      return message;
    }
  }
  return String(error);
}

/** Piece HTTP libraries vary; check the shapes actually seen in the wild. */
function extractStatus(error: unknown): number | undefined {
  if (typeof error !== 'object' || error === null) {
    return undefined;
  }
  const withStatus = error as { status?: unknown; statusCode?: unknown; response?: { status?: unknown } };
  const candidate = withStatus.status ?? withStatus.statusCode ?? withStatus.response?.status;
  return typeof candidate === 'number' ? candidate : undefined;
}

function extractRetryAfterSec(error: unknown): number | undefined {
  if (typeof error !== 'object' || error === null) {
    return undefined;
  }
  const headers = (error as { response?: { headers?: Record<string, unknown> } }).response?.headers;
  const raw = headers?.['retry-after'];
  const parsed = typeof raw === 'string' ? Number.parseInt(raw, 10) : undefined;
  return Number.isFinite(parsed) ? parsed : undefined;
}
