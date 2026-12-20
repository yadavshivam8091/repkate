"use client"

/**
 * useRunEventStream — live domain events for ONE run.
 *
 * Prefer passing the run's BE-provided `links.stream` (`streamPath`) so the FE
 * never hardcodes stream routes; the `runId` fallback builds the locked-contract
 * path for callers that only have the id. Wiring is a one-liner:
 *
 *   const { connected } = useRunEventStream({ streamPath: run.links?.stream, onEvent })
 */

import {
  useDomainEventStream,
  type UseDomainEventStream,
  type UseDomainEventStreamOptions,
} from "./use-domain-event-stream"

export interface UseRunEventStreamOptions extends UseDomainEventStreamOptions {
  /** The run's `links.stream` from the BE (preferred). */
  streamPath?: string | null
  /** Fallback: build the path from the run id. Null pauses the subscription. */
  runId?: string | null
}

export function useRunEventStream(options: UseRunEventStreamOptions): UseDomainEventStream {
  const { streamPath, runId, ...rest } = options
  const path =
    streamPath ?? (runId ? `/api/v1/workflow-orchestration/runs/${runId}/stream` : null)
  return useDomainEventStream(path, rest)
}
