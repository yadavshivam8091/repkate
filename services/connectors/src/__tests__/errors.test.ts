import { describe, expect, it } from 'vitest';
import { classify, ConnectorError, UnknownCapabilityError, UnsupportedActionError } from '../errors.js';

describe('classify', () => {
  it('passes a ConnectorError through unchanged', () => {
    const original = new ConnectorError('permanent', 'already classified');
    expect(classify(original)).toBe(original);
  });

  it('treats a 429 as rate_limited and reads retry-after', () => {
    const error = { status: 429, message: 'slow down', response: { headers: { 'retry-after': '30' } } };
    const result = classify(error);
    expect(result.kind).toBe('rate_limited');
    expect(result.retryAfterSec).toBe(30);
  });

  it('treats other 4xx as permanent — retrying cannot fix bad input', () => {
    const result = classify({ status: 403, message: 'missing scope' });
    expect(result.kind).toBe('permanent');
    expect(result.message).toBe('missing scope');
  });

  it('treats 5xx as transient', () => {
    expect(classify({ status: 503, message: 'unavailable' }).kind).toBe('transient');
  });

  it('defaults an unrecognised shape to transient — a wrongly-dead run is worse than a retry', () => {
    expect(classify(new Error('something broke')).kind).toBe('transient');
    expect(classify('a bare string').kind).toBe('transient');
  });

  it('reads status from statusCode and from a nested response.status', () => {
    expect(classify({ statusCode: 403, message: 'x' }).kind).toBe('permanent');
    expect(classify({ response: { status: 403 }, message: 'x' }).kind).toBe('permanent');
  });

  it('extracts a real Error message rather than stringifying the whole object', () => {
    expect(classify(new Error('rate limited by slack')).message).toBe('rate limited by slack');
  });

  it('UnknownCapabilityError and UnsupportedActionError are always permanent', () => {
    expect(new UnknownCapabilityError('x').kind).toBe('permanent');
    expect(new UnsupportedActionError('x', 'reason').kind).toBe('permanent');
  });
});
