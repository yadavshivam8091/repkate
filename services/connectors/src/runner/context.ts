import { UnsupportedActionError } from '../errors.js';

/**
 * Deliberately just enough to route and to fill AP's context.project/flows for
 * the rare piece that reads them — no run_id/step_id/attempt here. This service
 * tracks no runs, no steps, no attempts; that bookkeeping is execution's job.
 */
export interface RunMeta {
  capability: string;
  accountId: string;
  workflowId: string;
}

/** A file a piece produced. Raw bytes — this service does nothing with them
 * beyond handing them back. Uploading to MinIO is execution's job, not ours. */
export interface PendingAttachment {
  fileName: string;
  data: Buffer;
}

/**
 * The ActionContext AP pieces expect, shaped from the real type
 * (@activepieces/pieces-framework, context/index.d.ts) rather than assumed.
 *
 * We are always a ONE-SHOT synchronous call — our own workflow-level gates and
 * signals are how a run pauses (see repkate-workflow-execution-engine); a piece
 * asking to pause/resume/wait ITSELF is a capability we don't support, so those
 * hooks throw loud instead of silently no-opping (a silent no-op would look
 * like success while never actually doing what the piece asked).
 *
 * This service holds NO storage credentials and does no uploading — files.write
 * just records the bytes it was given (satisfying AP's `Promise<string>`
 * contract by echoing the file name back) and the caller reads them off
 * `attachments` after the run. Execution decides what "push to MinIO" means.
 */
export function buildContext(meta: RunMeta, auth: unknown, propsValue: Record<string, unknown>) {
  const attachments: PendingAttachment[] = [];

  const notSupported = (what: string) => () => {
    throw new UnsupportedActionError(meta.capability, `uses ${what}, which this service does not support`);
  };

  const context = {
    auth,
    propsValue,
    executionType: 'BEGIN',
    // step.name/run.id are cosmetic AP fields almost no action reads — the ones
    // that DO (via run.*) hit notSupported below regardless of what's here.
    step: { name: meta.capability },
    project: { id: meta.accountId, externalId: async () => undefined },
    server: { apiUrl: '', publicUrl: '', token: '' },
    store: buildEphemeralStore(),
    tags: { add: async () => undefined },
    files: {
      write: async ({ fileName, data }: { fileName: string; data: Buffer }) => {
        attachments.push({ fileName, data });
        return fileName;
      },
    },
    output: { update: async () => undefined },
    agent: { tools: notSupported('AI agent tools') },
    connections: { get: notSupported('cross-connection references') },
    flows: {
      list: notSupported('flow lookups'),
      current: { id: meta.workflowId, version: { id: '' } },
    },
    run: {
      id: '',
      stop: notSupported('run.stop'),
      respond: notSupported('run.respond'),
      createWaitpoint: notSupported('createWaitpoint (pause/resume) — our own workflow gates handle waiting'),
      waitForWaitpoint: notSupported('waitForWaitpoint'),
    },
  };

  return { context, attachments };
}

/**
 * A piece's `store` is ephemeral and scoped to one call — most actions never
 * touch it. Ceiling: any piece relying on state PERSISTING across separate
 * calls (rare for actions; more common in polling triggers, which this service
 * does not run) will not see what it wrote last time. Revisit with a
 * Valkey-backed store if a real capability needs it.
 */
function buildEphemeralStore() {
  const memory = new Map<string, unknown>();
  return {
    put: async <T,>(key: string, value: T) => {
      memory.set(key, value);
      return value;
    },
    get: async <T,>(key: string) => (memory.has(key) ? (memory.get(key) as T) : null),
    delete: async (key: string) => {
      memory.delete(key);
    },
  };
}
