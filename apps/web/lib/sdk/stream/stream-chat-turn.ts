"use client"

/**
 * streamChatTurn — the chat transport for conversation_service_v1.
 *
 * One POST whose RESPONSE BODY is the AG-UI SSE stream for exactly one turn.
 * The promise resolves when the turn ends (the server closes the stream after
 * RUN_FINISHED / RUN_ERROR). This is the counterpart to `core.ts`'s
 * `useEventStream`: same SSE client (`@microsoft/fetch-event-source`, chosen for
 * real Authorization headers + AbortController teardown), opposite lifecycle —
 * core.ts subscribes to a long-lived GET and reconnects forever; this runs one
 * request/response pair and is done.
 *
 * WHY RETRY IS DISABLED (the important bit): fetchEventSource retries by
 * re-issuing the request. Here the request CARRIES THE USER'S MESSAGE, so a
 * retry would post it a second time and run a duplicate turn. Every failure
 * path therefore throws out of `onerror`/`onclose`, which is the library's
 * documented way to stop the retry loop and reject. A turn that dies mid-stream
 * is surfaced to the caller, never silently re-sent.
 */

import { fetchEventSource } from "@microsoft/fetch-event-source"

import { API_BASE_URL, ApiError, getFreshAccessToken } from "@/lib/api/client"

/** Thrown for a non-OK response so the retry loop stops (see module docstring). */
class TurnStreamError extends Error {}

export interface StreamChatTurnOptions {
  /** Endpoint path, e.g. `/api/v1/conversations/sessions/{id}/chat`. */
  path: string
  /** AG-UI `RunAgentInput` request body. */
  body: unknown
  /** Every parsed SSE frame, in order. Decoding/meaning lives in the caller. */
  onFrame: (frame: unknown) => void
  /** Aborts the turn (component unmount / user navigation). */
  signal?: AbortSignal
}

/**
 * Run one chat turn. Resolves when the stream closes normally; rejects on
 * transport/HTTP failure (including `ApiError(409)` when a turn is already
 * running for this session — the backend claims the session before streaming,
 * so a busy session fails fast instead of opening a doomed stream).
 */
export async function streamChatTurn({
  path,
  body,
  onFrame,
  signal,
}: StreamChatTurnOptions): Promise<void> {
  await fetchEventSource(`${API_BASE_URL}${path}`, {
    method: "POST",
    signal,
    // Keep streaming when the tab is backgrounded. The default closes the
    // connection on hide and RECONNECTS on show — which here would re-POST the
    // message. A turn must survive a tab switch, not restart on one.
    openWhenHidden: true,
    headers: {
      "Content-Type": "application/json",
      Accept: "text/event-stream",
    },
    body: JSON.stringify(body),
    fetch: async (input, init) => {
      const token = await getFreshAccessToken()
      const headers = new Headers(init?.headers)
      if (token) headers.set("Authorization", `Bearer ${token}`)
      return fetch(input, { ...init, headers })
    },
    onopen: async (response) => {
      if (response.ok) return
      // Read the error envelope before throwing — this is the only chance to
      // get the backend's message (the body is consumed once).
      let detail: unknown
      try {
        detail = await response.json()
      } catch {
        // not JSON — status alone has to carry the meaning
      }
      throw new ApiError(
        response.status,
        response.status === 409
          ? "A turn is already running for this conversation."
          : `Chat turn failed (${response.status})`,
        detail,
      )
    },
    onmessage: (message) => {
      if (!message.data) return
      try {
        onFrame(JSON.parse(message.data))
      } catch {
        // A malformed frame shouldn't kill an otherwise healthy turn.
      }
    },
    // Normal end-of-turn: the server closed the stream. Returning (not throwing)
    // lets fetchEventSource resolve — no retry.
    onclose: () => {},
    onerror: (error) => {
      // Throwing (rather than returning a delay) stops the retry loop and
      // rejects the outer promise — see the module docstring.
      throw error instanceof ApiError || error instanceof TurnStreamError
        ? error
        : new TurnStreamError(
            error instanceof Error ? error.message : "Chat stream failed",
          )
    },
  })
}
