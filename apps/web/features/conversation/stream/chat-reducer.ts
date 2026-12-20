/**
 * Folds one turn's AG-UI events into chat state.
 *
 * Small on purpose — v1's stream is: RUN_STARTED, assistant text, our two CUSTOM
 * cards, then RUN_FINISHED or RUN_ERROR. No sequence dedupe, no generation
 * fence, no resync: one response body carries exactly one turn, in order, once.
 *
 * TOOL_CALL_* frames become the progress card's activity timeline — what the
 * agent is doing, in plain words, with timing. REASONING_* is ignored.
 */

import {
  asClarificationValue,
  asExecutionValue,
  asLayoutValue,
  asOpenPanelValue,
  asProgressValue,
  asSuggestions,
  type AguiEvent,
} from "@/lib/sdk/contract/agui";
import { asInteraction } from "@/lib/sdk/contract/interactions";
import {
  applyProgress,
  applyToolCall,
  type ChatStreamMessage,
  type ChatStreamState,
  type TurnProgressState,
} from "./state";

export function reduceChat(
  state: ChatStreamState,
  event: AguiEvent,
): ChatStreamState {
  switch (event.type) {
    // The turn is alive but has nothing to show yet — keep the working
    // indicator up until the first progress card or text arrives.
    case "RUN_STARTED":
      return { ...state, streaming: true, working: true, error: null, progress: null, layouts: [] };

    // The settled card stays on the reply it narrated — one quiet line ("Done ·
    // 3 steps", "Waiting for your go-ahead") that the next RUN_STARTED clears.
    // It used to leave with the turn, back when a settled card was a full
    // timeline sitting between messages; as a single line it is the receipt.
    // Screens streamed this turn go with it: what was saved is now on the page.
    case "RUN_FINISHED":
      return { ...state, streaming: false, working: false, layouts: [], progress: settle(state.progress) };

    case "RUN_ERROR":
      return {
        ...state,
        streaming: false,
        working: false,
        progress: null,
        layouts: [],
        error: event.message ?? "Something went wrong on that turn.",
        // A turn that died mid-sentence shouldn't leave a bubble spinning.
        messages: sealStreaming(state.messages),
      };

    case "TEXT_MESSAGE_START":
      return event.messageId
        ? {
            ...state,
            working: false,
            messages: openMessage(state.messages, event.messageId),
          }
        : state;

    case "TEXT_MESSAGE_CONTENT":
      return event.messageId && event.delta
        ? {
            ...state,
            working: false,
            messages: appendDelta(state.messages, event.messageId, event.delta),
          }
        : state;

    case "TEXT_MESSAGE_END":
      return event.messageId
        ? { ...state, messages: closeMessage(state.messages, event.messageId) }
        : state;

    case "TOOL_CALL_START":
    case "TOOL_CALL_ARGS":
    case "TOOL_CALL_END":
    case "TOOL_CALL_RESULT": {
      const progress = applyToolCall(state.progress, event);
      return progress === state.progress ? state : { ...state, working: false, progress };
    }

    case "CUSTOM":
      return custom(state, event);

    default:
      return state;
  }
}

function custom(state: ChatStreamState, event: AguiEvent): ChatStreamState {
  if (event.name === "progress") {
    const value = asProgressValue(event.value);
    // The card itself now shows what's happening, so the generic indicator stops.
    return value
      ? {
          ...state,
          working: false,
          progress: applyProgress(state.progress, value.step, value.status),
        }
      : state;
  }

  if (event.name === "suggestions") {
    const items = asSuggestions(event.value);
    return items ? { ...state, suggestions: items } : state;
  }

  if (event.name === "layout") {
    const value = asLayoutValue(event.value);
    return value ? { ...state, layouts: [...state.layouts, value] } : state;
  }

  if (event.name === "open_panel") {
    // Held past RUN_FINISHED on purpose: the panel has to stay open once the
    // turn that authored the workflow ends.
    const panel = asOpenPanelValue(event.value);
    return panel ? { ...state, openPanel: panel } : state;
  }

  if (event.name === "interaction") {
    // One event name, three cards — `kind` is what tells them apart.
    const interaction = asInteraction(event.value);
    if (interaction?.kind === "plan_approval") {
      return {
        ...state,
        working: false,
        messages: [
          ...state.messages,
          {
            id: `plan-${interaction.tool_call_id}`,
            role: "assistant",
            content: "",
            status: "complete",
            plan: interaction,
            planStatus: "pending",
          },
        ],
      };
    }
    const execution = asExecutionValue(event.value);
    if (execution) {
      return {
        ...state,
        working: false,
        messages: [
          ...state.messages,
          {
            id: `execution-${state.messages.length}`,
            role: "assistant",
            content: "",
            status: "complete",
            execution,
          },
        ],
      };
    }
    const value = asClarificationValue(event.value);
    if (!value) return state;
    // Render inline, at its real position in the transcript, as its own message.
    return {
      ...state,
      working: false,
      messages: [
        ...state.messages,
        {
          id: `clarification-${state.messages.length}`,
          role: "assistant",
          content: "",
          status: "complete",
          clarification: value.items,
          clarificationAnswered: false,
        },
      ],
    };
  }

  return state;
}

function openMessage(
  messages: ChatStreamMessage[],
  id: string,
): ChatStreamMessage[] {
  if (messages.some((message) => message.id === id)) return messages;
  return [...messages, { id, role: "assistant", content: "", status: "streaming" }];
}

function appendDelta(
  messages: ChatStreamMessage[],
  id: string,
  delta: string,
): ChatStreamMessage[] {
  let found = false;
  const next = messages.map((message) => {
    if (message.id !== id) return message;
    found = true;
    return { ...message, content: message.content + delta };
  });
  return found
    ? next
    : [...next, { id, role: "assistant", content: delta, status: "streaming" }];
}

function closeMessage(
  messages: ChatStreamMessage[],
  id: string,
): ChatStreamMessage[] {
  return messages.map((message) =>
    message.id === id ? { ...message, status: "complete" } : message,
  );
}

function sealStreaming(messages: ChatStreamMessage[]): ChatStreamMessage[] {
  return messages.map((message) =>
    message.status === "streaming" ? { ...message, status: "interrupted" } : message,
  );
}

export { initialChatState, addOptimisticUserMessage } from "./state";
export type {
  ChatStreamState,
  ChatStreamMessage,
  TurnProgressState,
} from "./state";

/** A turn that ended mid-sequence (it stopped to ask) leaves no stage spinning
 *  and nothing "still ahead" — the card becomes the receipt of what ran. */
function settle(progress: TurnProgressState | null): TurnProgressState | null {
  if (!progress) return null;
  const stages = { ...progress.stages };
  for (const step of progress.order) {
    if (stages[step] === "active") stages[step] = "done";
  }
  const now = Date.now();
  return {
    ...progress,
    stages,
    settled: true,
    endedAt: now,
    activities: progress.activities?.map((item) =>
      item.endedAt === null ? { ...item, endedAt: now } : item,
    ),
  };
}
