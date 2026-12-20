"use client";

/**
 * Loads the backend conversation session for a `/chat/[id]` route.
 *
 * Session-first: the route id IS a real `conversation_session.id` — every entry
 * point (home composer, template "Use", workflow detail "Edit in builder")
 * creates or get-or-creates the session server-side BEFORE navigating here. So
 * this hook just fetches the record; it never mints ids, sniffs `wf_` prefixes,
 * or caches a routeId→sessionId map in the browser (all removed with the old
 * local-handoff scheme).
 *
 * It exposes the session's `workflowId` — NULL for a fresh draft chat, set once
 * composition creates+binds the workflow. That field (not the URL) is what tells
 * the builder "am I editing a real workflow yet?".
 *
 * Read through react-query on purpose: the /chat/[id] route reads the session
 * once to pick WHICH screen to mount (scope=app vs everything else), and the
 * mounted screen's chat hook reads it again a moment later — one key, one
 * fetch, instead of two GETs for the same durable row.
 */

import { useQuery } from "@tanstack/react-query";

import { getSession, type SessionScope } from "@/lib/api/conversations";

export interface UseConversationSession {
  /** The backend conversation session id to stream + submit against, or null until loaded. */
  sessionId: string | null;
  /** The workflow this session is bound to, or null while it's still a draft chat. */
  workflowId: string | null;
  /** Which builder this session drives (workflow canvas vs app view), or null until loaded. */
  scope: SessionScope | null;
  /** The app this session authors (scope=app) or belongs to (scope=workflow). */
  appId: string | null;
  /** Where an app conversation was looking when it last ended a turn. */
  focusRef: string | null;
  ready: boolean;
  /** A human-readable load error (so failures are visible, not silent), or null. */
  error: string | null;
}

export function useConversationSession(
  routeId: string | null,
): UseConversationSession {
  // The session already exists (an entry point created it) — load it to learn
  // whether it's bound to a workflow yet. On refresh/direct-link this is just a
  // read of a durable row.
  const { data: session, error } = useQuery({
    queryKey: ["conversation-session", routeId],
    queryFn: () => getSession(routeId!),
    enabled: routeId !== null,
    // Long enough for the route switch and the screen's own read to share one
    // fetch; short enough that a later remount re-reads the row (which may have
    // been bound to a workflow in the meantime).
    staleTime: 5_000,
    refetchOnWindowFocus: false,
    retry: false,
  });

  return {
    sessionId: session?.id ?? null,
    workflowId: session?.workflow_id ?? null,
    scope: session?.scope ?? null,
    appId: session?.app_id ?? null,
    focusRef: session?.focus_ref ?? null,
    ready: session !== undefined,
    error: error
      ? error instanceof Error
        ? error.message
        : "Could not load the chat session."
      : null,
  };
}
