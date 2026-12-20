"use client";

/**
 * Fire the opening message an entry point stashed for this session.
 *
 * The home composer (and every other "start talking" door) seeds the user's
 * first line into sessionStorage and navigates to /chat/[id]; whichever build
 * screen mounts there sends it over the real stream exactly once. Shared by
 * the workflow and app build chats — the handoff is about the SESSION, not
 * about what the conversation authors.
 */

import { useEffect, useRef } from "react";

import { loadChat, saveChat } from "./chat-store";

export function useSeedFirstPrompt(
  routeSessionId: string,
  ready: boolean,
  send: (text: string, metadata?: Record<string, unknown>) => Promise<void>,
): void {
  const seededRef = useRef(false);
  useEffect(() => {
    if (!ready || seededRef.current) return;
    // Deferred out of the commit, on purpose. When the route already loaded
    // the session, react-query answers from cache and `ready` is true on the
    // FIRST render — so this effect and useChatStream's abort-on-unmount
    // effect mount in the same commit, and React Strict Mode's synthetic
    // mount → cleanup → mount pass runs that abort cleanup right after a send
    // started here, killing the request (POST aborted at 1ms, no error: the
    // send's catch sees `aborted` and returns). Live: every fresh chat opened
    // empty. A timer fires after both passes; its cleanup cancels the pass-1
    // timer, and a real unmount before it fires leaves the seed for the next
    // mount instead of losing it.
    const timer = window.setTimeout(() => {
      if (seededRef.current) return;
      seededRef.current = true;
      const firstUser = loadChat(routeSessionId).find((message) => message.role === "user");
      if (!firstUser) return;
      // Cleared BEFORE the send, not after it. An authoring turn runs ~20s, and
      // clearing on resolve leaves the seed live for that whole window: reload
      // mid-turn and `seededRef` resets, the seed is still there, and the same
      // opening message fires a SECOND full authoring run on the same session.
      // Losing the seed on a failed send is the cheaper failure — the composer
      // is right there, and the send error already surfaces in the chat.
      saveChat(routeSessionId, []);
      // Plain text classifies itself; a template pick rides its `template_setup`
      // metadata so the backend answers with the setup card, no model involved.
      void send(firstUser.content, firstUser.metadata).catch((error) => {
        console.error("[chat] opening message submit failed", error);
      });
    }, 0);
    return () => window.clearTimeout(timer);
  }, [ready, routeSessionId, send]);
}
