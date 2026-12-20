import { buildServer } from './app.js';
import { config } from './config.js';

const app = buildServer();

app.listen({ port: config.port, host: '0.0.0.0' }).catch((error) => {
  app.log.error(error);
  process.exit(1);
});

/**
 * Drain on shutdown. A connector call is a live request to a third-party API —
 * killing it mid-flight can leave a side effect the caller never learns about
 * (a message sent, a record created, but no result returned). ``app.close()``
 * stops accepting new requests and lets in-flight ones finish.
 *
 * The timeout is the backstop: a provider that never responds must not hold the
 * container past the orchestrator's own kill deadline.
 */
const SHUTDOWN_GRACE_MS = 15_000;
let shuttingDown = false;

for (const signal of ['SIGTERM', 'SIGINT'] as const) {
  process.on(signal, () => {
    if (shuttingDown) {
      return;
    }
    shuttingDown = true;
    app.log.info({ signal }, 'shutting down — draining in-flight connector calls');

    const forced = setTimeout(() => {
      app.log.warn('drain timed out; exiting anyway');
      process.exit(1);
    }, SHUTDOWN_GRACE_MS);
    forced.unref();

    app
      .close()
      .then(() => {
        app.log.info('drained cleanly');
        process.exit(0);
      })
      .catch((error) => {
        app.log.error(error, 'shutdown failed');
        process.exit(1);
      });
  });
}
