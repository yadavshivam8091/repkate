import { createHash } from 'node:crypto';
import Fastify, { type FastifyInstance } from 'fastify';
import { config } from './config.js';
import { ConnectionTester } from './connections/tester.js';
import { CredentialClient } from './credentials/credentialClient.js';
import { classify } from './errors.js';
import { Registry } from './registry/registry.js';
import { ActivepieceRunner } from './runner/pieceRunner.js';
import { RepkateRunner } from './runner/repkateRunner.js';
import { CONNECTORS } from './custom/index.js';
import { SemaphoreRegistry } from './concurrency/semaphore.js';
import type {
  ExecuteRequest,
  ExecuteResponse,
  TestConnectionRequest,
  TestConnectionResponse,
  WireAttachment,
} from './types.js';

export interface ServerDeps {
  runner: ActivepieceRunner;
  repkateRunner: RepkateRunner;
  registry: Registry;
  credentials: CredentialClient;
  semaphores: SemaphoreRegistry;
  connections: ConnectionTester;
}

export function buildDefaultDeps(): ServerDeps {
  const registry = new Registry();
  return {
    runner: new ActivepieceRunner(registry),
    repkateRunner: new RepkateRunner(registry, CONNECTORS),
    registry,
    credentials: new CredentialClient(config.backend.baseUrl, config.backend.serviceToken),
    semaphores: new SemaphoreRegistry(config.maxConcurrentPerCapability),
    connections: new ConnectionTester(registry, CONNECTORS),
  };
}

export function buildServer(deps: ServerDeps = buildDefaultDeps()): FastifyInstance {
  const app = Fastify({ logger: true });

  // Everything under /v1 handles credentials — test/ receives them in plaintext,
  // execute/ redeems a connection_id into live ones. /health stays open so a
  // container healthcheck needs no secret.
  const inboundToken = config.inboundToken;
  if (inboundToken) {
    app.addHook('onRequest', async (request, reply) => {
      if (!request.url.startsWith('/v1/')) {
        return;
      }
      const header = request.headers.authorization ?? '';
      const supplied = header.startsWith('Bearer ') ? header.slice(7) : '';
      if (!timingSafeEqual(supplied, inboundToken)) {
        await reply.code(401).send({ status: 'error', kind: 'permanent', message: 'unauthorized' });
      }
    });
  } else {
    app.log.warn(
      'CONNECTOR_SERVICE_TOKEN is not set — /v1 endpoints accept unauthenticated '
        + 'requests carrying provider credentials. Acceptable on localhost only.',
    );
  }

  app.post<{ Body: ExecuteRequest }>('/v1/execute', async (request, reply) => {
    const body = request.body;

    try {
      const auth = body.connection_id ? await deps.credentials.resolve(body.connection_id) : undefined;
      const loaded = await deps.registry.load(body.capability, body.capability_version);

      const result = await deps.semaphores.for(body.capability).run(() => {
        const meta = {
          capability: body.capability,
          accountId: body.account_id ?? '',
          workflowId: body.workflow_id ?? '',
        };
        if (loaded.definition.executor.runner === 'RepkateRunner') {
          return deps.repkateRunner.execute(meta, body.capability_version, auth, body.input, loaded.definition);
        }
        return deps.runner.execute(meta, body.capability_version, auth, body.input);
      });

      const attachments: WireAttachment[] | undefined = result.attachments.length
        ? result.attachments.map((attachment) => ({
            file_name: attachment.fileName,
            data: attachment.data.toString('base64'),
          }))
        : undefined;

      const success: ExecuteResponse = {
        status: 'ok',
        output: result.output,
        ...(attachments ? { attachments } : {}),
      };
      return reply.code(200).send(success);
    } catch (error) {
      const classified = classify(error);
      const body: ExecuteResponse = {
        status: 'error',
        kind: classified.kind,
        message: classified.message,
        ...(classified.retryAfterSec !== undefined ? { retry_after_sec: classified.retryAfterSec } : {}),
      };
      // The status code is a fallback for callers that don't read the body;
      // the engine's ExecutorErrors reads `kind` first and trusts it over any
      // status code, so the code below only has to be roughly right.
      const statusCode = classified.kind === 'permanent' ? 400 : classified.kind === 'rate_limited' ? 429 : 502;
      return reply.code(statusCode).send(body);
    }
  });

  app.post<{ Body: TestConnectionRequest }>('/v1/connections/test', async (request, reply) => {
    const { provider, credentials } = request.body;
    try {
      const result = await deps.connections.test(provider, credentials);
      return reply.code(200).send(result satisfies TestConnectionResponse);
    } catch (error) {
      // Reaching the provider is the test; failing to LOAD the piece is not a
      // verdict on the credential, so it stays an error rather than valid:false.
      const classified = classify(error);
      return reply.code(classified.kind === 'permanent' ? 400 : 502).send({
        status: 'error',
        kind: classified.kind,
        message: classified.message,
      });
    }
  });

  app.get('/health', async () => ({ status: 'ok' }));

  return app;
}

/** Constant-time compare so a wrong token can't be recovered byte-by-byte. */
function timingSafeEqual(supplied: string, expected: string): boolean {
  const a = Buffer.from(supplied);
  const b = Buffer.from(expected);
  // Compare a fixed-length digest instead of bailing on length, which would
  // otherwise leak the token's length through response timing.
  return createHash('sha256').update(a).digest().equals(createHash('sha256').update(b).digest());
}
