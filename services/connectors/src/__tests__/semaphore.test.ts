import { describe, expect, it } from 'vitest';
import { Semaphore, SemaphoreRegistry } from '../concurrency/semaphore.js';

describe('Semaphore', () => {
  it('runs immediately under the cap', async () => {
    const semaphore = new Semaphore(2);
    const result = await semaphore.run(async () => 'done');
    expect(result).toBe('done');
  });

  it('queues callers past the cap and releases them in order', async () => {
    const semaphore = new Semaphore(1);
    const order: number[] = [];
    let releaseFirst!: () => void;

    const first = semaphore.run(
      () =>
        new Promise<void>((resolve) => {
          releaseFirst = resolve;
        }),
    );
    const second = semaphore.run(async () => {
      order.push(2);
    });

    // Second cannot start yet — the slot is held by the first call.
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(order).toEqual([]);

    releaseFirst();
    await first;
    await second;
    expect(order).toEqual([2]);
  });

  it('releases the slot even when the task throws', async () => {
    const semaphore = new Semaphore(1);
    await expect(
      semaphore.run(async () => {
        throw new Error('boom');
      }),
    ).rejects.toThrow('boom');

    // If release() were skipped on error, this would hang forever.
    await expect(semaphore.run(async () => 'ok')).resolves.toBe('ok');
  });
});

describe('SemaphoreRegistry', () => {
  it('gives each capability its own semaphore, so one busy provider cannot starve another', () => {
    const registry = new SemaphoreRegistry(1);
    expect(registry.for('connector.slack.send_message')).not.toBe(registry.for('connector.gmail.send'));
  });

  it('returns the same semaphore for repeated lookups of one capability', () => {
    const registry = new SemaphoreRegistry(1);
    expect(registry.for('connector.slack.send_message')).toBe(registry.for('connector.slack.send_message'));
  });
});
