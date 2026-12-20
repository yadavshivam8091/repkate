/**
 * A plain per-process concurrency guard — "connector busy" — not a distributed
 * rate limiter. This service is an HTTP proxy with no real CPU work, so the cap
 * exists to bound memory/sockets under a runaway caller, not to enforce a
 * provider's actual quota (that stays outside this service, by design).
 *
 * One instance per capability so a slow provider can't starve every other
 * connector's slots.
 */
export class Semaphore {
  private available: number;
  private readonly waiters: Array<() => void> = [];

  constructor(private readonly max: number) {
    this.available = max;
  }

  async run<T>(fn: () => Promise<T>): Promise<T> {
    await this.acquire();
    try {
      return await fn();
    } finally {
      this.release();
    }
  }

  private acquire(): Promise<void> {
    if (this.available > 0) {
      this.available -= 1;
      return Promise.resolve();
    }
    return new Promise((resolve) => this.waiters.push(resolve));
  }

  private release(): void {
    const next = this.waiters.shift();
    if (next) {
      next();
      return;
    }
    this.available += 1;
  }
}

export class SemaphoreRegistry {
  private readonly byCapability = new Map<string, Semaphore>();

  constructor(private readonly maxPerCapability: number) {}

  for(capability: string): Semaphore {
    let semaphore = this.byCapability.get(capability);
    if (!semaphore) {
      semaphore = new Semaphore(this.maxPerCapability);
      this.byCapability.set(capability, semaphore);
    }
    return semaphore;
  }
}
