import jsonata from 'jsonata';

import type { RepkateConnector } from '../types.js';
import { jsonataAuth } from './auth.js';

/**
 * Reshape data between steps with a JSONata expression.
 *
 * Lives HERE rather than in the execution engine for two reasons: JSONata is a
 * JavaScript spec whose reference implementation is this npm package, and it
 * exposes non-deterministic functions ($now, $millis) that would break Temporal
 * replay if evaluated inside workflow code. Running it as a normal connector
 * call makes it an activity, so its result is recorded in history once.
 */
export const jsonataConnector: RepkateConnector = {
  provider: 'jsonata',
  auth: jsonataAuth,
  actions: {
    apply: async (_auth, input) => {
      const expression = input.expression;
      if (typeof expression !== 'string' || !expression.trim()) {
        throw new Error('jsonata: `expression` is required');
      }
      let compiled;
      try {
        compiled = jsonata(expression);
      } catch (error) {
        // A bad expression is the author's mistake and will never succeed on a
        // retry, so fail with the parser's own message rather than a generic one.
        throw new Error(`jsonata: invalid expression — ${message(error)}`);
      }
      try {
        // `undefined` is JSONata's "no match"; JSON has no such value, so it is
        // normalised to null rather than silently dropping the output key.
        const result = await compiled.evaluate(input.data);
        return { result: result === undefined ? null : result };
      } catch (error) {
        throw new Error(`jsonata: evaluation failed — ${message(error)}`);
      }
    },
  },
};

function message(error: unknown): string {
  if (error instanceof Error) return error.message;
  if (error && typeof error === 'object' && 'message' in error) {
    return String((error as { message: unknown }).message);
  }
  return String(error);
}

export default jsonataConnector;
