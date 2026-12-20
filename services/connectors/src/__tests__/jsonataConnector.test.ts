import { describe, expect, it } from 'vitest';

import { jsonataConnector } from '../custom/jsonata/index.js';
import { RepkateAuth, buildAuthContext } from '../custom/auth.js';

const auth = buildAuthContext(RepkateAuth.none(), undefined);
const apply = (input: Record<string, unknown>) => jsonataConnector.actions.apply(auth, input);

describe('transform.jsonata.apply', () => {
  it('reshapes an object', async () => {
    expect(
      await apply({
        expression: '{ "name": customer.first & " " & customer.last, "total": $sum(items.price) }',
        data: { customer: { first: 'Priya', last: 'Sharma' }, items: [{ price: 10 }, { price: 32 }] },
      }),
    ).toEqual({ result: { name: 'Priya Sharma', total: 42 } });
  });

  it('keeps native types rather than stringifying', async () => {
    expect(await apply({ expression: 'score', data: { score: 84 } })).toEqual({ result: 84 });
    expect(await apply({ expression: 'ok', data: { ok: true } })).toEqual({ result: true });
    expect(await apply({ expression: 'ids', data: { ids: [1, 2] } })).toEqual({ result: [1, 2] });
  });

  it('turns a no-match into null, not a missing key', async () => {
    // JSONata returns `undefined` for no match. JSON has no such value, so
    // passing it through would silently drop `result` from the step output and
    // make every downstream reference to it fail as "absent".
    expect(await apply({ expression: 'nope', data: { a: 1 } })).toEqual({ result: null });
  });

  it('rejects a missing expression instead of returning the input', async () => {
    await expect(apply({ data: { a: 1 } })).rejects.toThrow('`expression` is required');
    await expect(apply({ expression: '   ', data: {} })).rejects.toThrow('`expression` is required');
  });

  it('reports a bad expression with the parser reason', async () => {
    await expect(apply({ expression: '{{{', data: {} })).rejects.toThrow(/invalid expression/);
  });

  it('reports an evaluation failure separately from a parse failure', async () => {
    // Parses fine, blows up on the data — a different author mistake.
    await expect(apply({ expression: '$sum(name)', data: { name: 'not a number' } }))
      .rejects.toThrow(/evaluation failed/);
  });

  it('needs no credential', () => {
    expect(jsonataConnector.auth.type).toBe('none');
    // No validate(): there is no provider to ask, so a credential test would be
    // meaningless rather than merely absent.
    expect(jsonataConnector.validate).toBeUndefined();
  });
});
