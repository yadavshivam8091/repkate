"use client"

/**
 * useEventStream — THE shared stream-connection core (the "class" every live
 * page instantiates). Built on `@microsoft/fetch-event-source` (production SSE:
 * real Authorization headers, AbortController teardown, controlled retry)
 * instead of the header-less native `EventSource`.
 *
 * One instance per (page, resource): connects when the component mounts (and
 * `url` is set), disconnects INSTANTLY on unmount / url change via abort.
 * Auth rides the same token path as REST (`getFreshAccessToken`) — no more
 * `access_token` query params in URLs/logs.
 *
 * This layer owns MECHANICS ONLY: connect, parse `data:` lines to JSON frames,
 * bounded-backoff reconnect, connection state. Meaning lives in decoders above
 * it (workflow/run envelope decoder, chat reducer) — pass `onFrame`.
 */

import { fetchEventSource } from "@microsoft/fetch-event-source"
import { useEffect, useRef, useState } from "react"

import { API_BASE_URL, getFreshAccessToken } from "@/lib/api/client"

/** Backoff: 1s, 2s, 4s, 8s, then every 15s. Resets on a successful open. */
const RETRY_BASE_MS = 1000
const RETRY_MAX_MS = 15000

/** Raised in fatal cases (auth impossible); stops the retry loop. */
class FatalStreamError extends Error {}

export interface UseEventStreamOptions {
  /**
   * Stream path or absolute URL. Relative paths (from a resource's `links`)
   * are prefixed with `API_BASE_URL`. Null pauses (no connection).
   */
  url: string | null
  /** False tears the connection down (defaults true). */
  enabled?: boolean
  /** Every parsed SSE frame (raw JSON object). Decoders interpret it. */
  onFrame: (frame: unknown, meta: { lastEventId: string | null }) => void
  /** Fired on each successful (re)open — refetch snapshots / catch-up here. */
  onConnected?: () => void
  /** Fired when the connection drops (before a retry is scheduled). */
  onDisconnected?: () => void
}

export interface UseEventStream {
  /** True while the stream is open. False while paused/reconnecting. */
  connected: boolean
  /** Last SSE `id:` seen (the chat plane's resume cursor). Null if none. */
  lastEventId: string | null
}

function resolveUrl(url: string): string {
  if (url.startsWith("http://") || url.startsWith("https://")) return url
  return `${API_BASE_URL}${url}`
}

export function useEventStream(options: UseEventStreamOptions): UseEventStream {
  const { url, enabled = true } = options
  const [connected, setConnected] = useState(false)
  const [lastEventId, setLastEventId] = useState<string | null>(null)
  // Latest callbacks behind a ref so inline props don't tear the stream down.
  const optionsRef = useRef(options)
  optionsRef.current = options

  useEffect(() => {
    if (!enabled || !url) return

    const controller = new AbortController()
    let attempt = 0

    void fetchEventSource(resolveUrl(url), {
      signal: controller.signal,
      // Fresh Authorization per attempt (tokens refresh mid-stream lifetimes).
      fetch: async (input, init) => {
        const token = await getFreshAccessToken()
        if (!token) {
          // NOT fatal: a null token here is usually the client auth store not
          // having caught up yet (e.g. right at mount), not a real logout —
          // the server's 401 on an actual bad/missing token is what's fatal,
          // and that's handled below in onopen. Throwing a *retryable* error
          // lets fetchEventSource's normal backoff try again shortly instead
          // of abandoning the stream forever on a one-off timing hiccup.
          console.warn("[stream] no access token yet, will retry", resolveUrl(url))
          throw new Error("no_access_token_yet")
        }
        const headers = new Headers(init?.headers)
        headers.set("Authorization", `Bearer ${token}`)
        return fetch(input, { ...init, headers })
      },
      // Tab hidden → library closes the stream; visible again → reconnects and
      // onConnected refetches/catches up. Background tabs cost nothing.
      onopen: async (response) => {
        if (!response.ok) {
          // A 401 can be a short-lived token-refresh race during app/session startup.
          // Retry it so the next attempt obtains a fresh token. Authorization failures
          // and missing resources are stable for this stream and should stop retries.
          if ([403, 404].includes(response.status)) {
            throw new FatalStreamError(`stream_open_${response.status}`)
          }
          throw new Error(`stream_open_${response.status}`)
        }
        attempt = 0
        setConnected(true)
        optionsRef.current.onConnected?.()
      },
      onmessage: (message) => {
        if (message.id) setLastEventId(message.id)
        if (!message.data) return
        let frame: unknown
        try {
          frame = JSON.parse(message.data)
        } catch {
          return
        }
        optionsRef.current.onFrame(frame, { lastEventId: message.id || null })
      },
      onclose: () => {
        // Server closed cleanly — treat like a drop and retry.
        setConnected(false)
        optionsRef.current.onDisconnected?.()
        throw new Error("stream_closed")
      },
      onerror: (error) => {
        setConnected(false)
        optionsRef.current.onDisconnected?.()
        if (error instanceof FatalStreamError) {
          console.error("[stream] fatal, giving up:", resolveUrl(url), error.message)
          throw error // stop retrying
        }
        const delay = Math.min(RETRY_BASE_MS * 2 ** attempt, RETRY_MAX_MS)
        attempt += 1
        console.warn(
          `[stream] connection error, retrying in ${delay}ms (attempt ${attempt}):`,
          resolveUrl(url),
          error instanceof Error ? error.message : error,
        )
        return delay
      },
    }).catch((err) => {
      // Fatal stop or abort — the hook's `connected=false` already reflects it,
      // but this must still be visible; a silently-abandoned stream is exactly
      // the "compose never replies" failure mode this logging exists to catch.
      if (err?.name !== "AbortError") {
        console.error("[stream] stopped permanently:", resolveUrl(url), err)
      }
    })

    return () => {
      // INSTANT teardown when the page unmounts or the url changes.
      controller.abort()
      setConnected(false)
    }
  }, [enabled, url])

  return { connected, lastEventId }
}
