"use client"

/**
 * useDomainEventStream — the workflow/run DECODER on top of the shared
 * {@link useEventStream} core.
 *
 * Accepts a stream path (ideally the resource's BE-provided `links.stream`),
 * keeps only AG-UI `CUSTOM{name:"workflow.event"}` envelopes, dedupes by
 * `event_id` (capped window — reconnect/catch-up can resend), and fans the
 * typed {@link WorkflowDomainEvent} out to `onEvent` / an optional workspace
 * bus. Connection mechanics (auth header, instant abort on unmount, bounded
 * retry) are entirely the core's job.
 *
 * Snapshot-first: load run/workflow state from REST before enabling this, and
 * use `onConnected` to catch up (`GET .../events?after_sequence=`) on every
 * (re)connect.
 */

import { useRef, useState } from "react"

import { WORKFLOW_EVENT_NAME, type WorkflowDomainEvent } from "../contract"
import { useEventStream } from "./core"
import type { WorkspaceEventBus } from "./workspace-event-bus"

/** One AG-UI `data:` frame. Frames with a different `name` (or no value) are dropped. */
interface AguiCustomEnvelope {
  type?: string
  name?: string
  value?: WorkflowDomainEvent
}

/** Cap on remembered event ids so long-lived streams don't grow the dedup set unbounded. */
const MAX_SEEN_EVENT_IDS = 5000

export interface UseDomainEventStreamOptions {
  /** False pauses the subscription (defaults true). */
  enabled?: boolean
  /** Optional workspace bus every accepted event is published to. */
  bus?: WorkspaceEventBus<WorkflowDomainEvent>
  onEvent?: (event: WorkflowDomainEvent) => void
  /** Fired on every successful (re)open — do the snapshot/catch-up refetch here. */
  onConnected?: () => void
  /** Fired when the stream drops (the core retries with backoff on its own). */
  onDisconnected?: () => void
}

export interface UseDomainEventStream {
  /** True while the SSE connection is open. Drops to false on disconnect/reconnect. */
  connected: boolean
  /** Highest `sequence` seen so far — the `after_sequence` catch-up cursor. */
  latestSequence: number
}

/** Subscribe to one domain-event stream path (e.g. a run's `links.stream`). Null pauses. */
export function useDomainEventStream(
  path: string | null,
  options: UseDomainEventStreamOptions = {},
): UseDomainEventStream {
  const { enabled = true } = options
  const [latestSequence, setLatestSequence] = useState(0)
  const optionsRef = useRef(options)
  optionsRef.current = options
  const seenEventIdsRef = useRef<Set<string>>(new Set())

  const { connected } = useEventStream({
    url: path,
    enabled,
    onConnected: () => optionsRef.current.onConnected?.(),
    onDisconnected: () => optionsRef.current.onDisconnected?.(),
    onFrame: (frame) => {
      const envelope = frame as AguiCustomEnvelope
      if (envelope.name !== WORKFLOW_EVENT_NAME || envelope.value === undefined) return
      const event = envelope.value

      if (event.event_id) {
        const seen = seenEventIdsRef.current
        if (seen.has(event.event_id)) return
        seen.add(event.event_id)
        if (seen.size > MAX_SEEN_EVENT_IDS) {
          // Sets iterate in insertion order — evict the oldest remembered id.
          const oldest = seen.values().next().value
          if (oldest !== undefined) seen.delete(oldest)
        }
      }
      if (typeof event.sequence === "number" && event.sequence > 0) {
        setLatestSequence((current) => Math.max(current, event.sequence))
      }

      optionsRef.current.bus?.publish(event)
      optionsRef.current.onEvent?.(event)
    },
  })

  return { connected, latestSequence }
}
