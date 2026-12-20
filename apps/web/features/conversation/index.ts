/**
 * Conversation (chat) feature module — public surface.
 *
 * Layout:
 *   stream/      one-turn AG-UI reducer + the hook that POSTs a turn and streams it
 *   components/  thread UI atoms (progress card, clarification card, status)
 *   session/     conversation-session bootstrap + first-prompt handoff
 *
 * Wire contract (event types) lives in lib/sdk/contract/agui — shared with the backend.
 *
 * Deliberately NARROW: only what other features import. The reducer's internals,
 * the thread atoms and the card components are imported from their own modules by
 * the chat pane that renders them, and re-exporting them here only made dead
 * exports look alive.
 */

export { useChatStream } from "./stream/use-chat-stream";
export type { UseChatStream } from "./stream/use-chat-stream";
export type {
  ChatStreamState,
  ChatStreamMessage,
  TurnProgressState,
} from "./stream/state";

export { useConversationSession } from "./session/use-conversation-session";
export type { UseConversationSession } from "./session/use-conversation-session";
export { useSeedFirstPrompt } from "./session/use-seed-first-prompt";
export { seedChat, loadChat, saveChat } from "./session/chat-store";
export type { ChatMessage } from "./session/chat-store";
