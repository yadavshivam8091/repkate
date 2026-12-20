"use client";

/**
 * First-prompt handoff (sessionStorage). The home composer seeds the user's opening
 * message and navigates to /chat/[id]; the build session reads it once, sends it over
 * the real stream, then clears the seed after the durable submit is acknowledged.
 */
type ChatRole = "user" | "assistant";

export type ChatMessage = {
  id: string;
  role: ChatRole;
  content: string;
  /** Turn metadata sent as `forwarded_props` — e.g. a template pick's
   *  `{ template_setup: <id> }`. */
  metadata?: Record<string, unknown>;
};

const PREFIX = "repkate.chat.";

export function seedChat(id: string, messages: ChatMessage[]): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.setItem(PREFIX + id, JSON.stringify(messages));
}

export function loadChat(id: string): ChatMessage[] {
  if (typeof window === "undefined") return [];
  try {
    return JSON.parse(
      window.sessionStorage.getItem(PREFIX + id) ?? "[]",
    ) as ChatMessage[];
  } catch {
    return [];
  }
}

export function saveChat(id: string, messages: ChatMessage[]): void {
  if (typeof window === "undefined") return;
  window.sessionStorage.setItem(PREFIX + id, JSON.stringify(messages));
}
