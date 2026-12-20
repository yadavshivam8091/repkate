/**
 * Chat state for conversation_service_v1 — what one turn's AG-UI stream folds into.
 *
 * Deliberately small. The old two-connection transport needed generation fences,
 * sequence cursors, resync flags and supersede bookkeeping because many turns
 * shared one long-lived session stream. v1 has none of that: one POST is one
 * turn, its response body is that turn's entire stream, and it closes at the
 * end — so there is nothing to dedupe, fence, or resume.
 *
 * What the UI renders: the assistant's text, plus our two cards (progress and
 * clarification). Tool-call frames feed the progress card's activity line;
 * reasoning frames are ignored.
 */

import type {
  ClarificationItem,
  ProgressStatus,
  ProgressStep,
} from "@/lib/sdk/contract/agui";
import { asExecutionValue } from "@/lib/sdk/contract/agui";
import type {
  ExecutionValue,
  LayoutValue,
  OpenPanelValue,
  SuggestionItem,
} from "@/lib/sdk/contract/agui";
import { asInteraction } from "@/lib/sdk/contract/interactions";
import type {
  InteractionStatus,
  PlanApprovalInteraction,
} from "@/lib/sdk/contract/interactions";
import { describeToolCall } from "./activity";
import type { MessageOut } from "@/lib/api/conversations";

export type ChatMessageStatus = "streaming" | "complete" | "interrupted";

/** Live progress for the current turn. Never persisted — the backend tracks
 *  nothing, and the card disappears when the turn ends. */
export interface TurnProgressState {
  /** Latest status per stage. */
  stages: Partial<Record<ProgressStep, ProgressStatus>>;
  /** Arrival order, so an unknown route still renders in a sensible order. */
  order: ProgressStep[];
  /** The route stage (authoring / running / gathering), once known — lets the
   *  card show the stages still ahead, not only those already reported. */
  route: ProgressStep | null;
  /** The turn has ended: what ran is the whole story, nothing is "ahead". */
  settled?: boolean;
  /** When visible work began / ended (ms epoch) — the card's elapsed time. */
  startedAt?: number;
  endedAt?: number;
  /** Every tool call this turn, in order — the timeline behind the one line. */
  activities?: Activity[];
}

/** One thing the agent did: a tool call, in the person's words, with its timing. */
export interface Activity {
  id: string;
  name: string;
  /** JSON args, accumulated from TOOL_CALL_ARGS deltas until TOOL_CALL_END. */
  args: string;
  /** What it is doing, in plain words; null while not worth a line. */
  text: string | null;
  /** The stage it ran inside. */
  stage: ProgressStep | null;
  at: number;
  /** Set when the tool returned; null while it is still running. */
  endedAt: number | null;
}

/** The activity still running, if it has anything to say. */
export function currentActivity(progress: TurnProgressState | null): Activity | null {
  const open = progress?.activities?.findLast((item) => item.endedAt === null) ?? null;
  return open?.text ? open : null;
}

export interface ChatStreamMessage {
  id: string;
  role: "assistant" | "user";
  content: string;
  parts?: Array<Record<string, unknown>>;
  status: ChatMessageStatus;
  /** Set when this message carries a clarification card. */
  clarification?: ClarificationItem[] | null;
  /** True once the card has been answered (or superseded by a newer one). */
  clarificationAnswered?: boolean;
  /** Set when this message carries a publish/run card. */
  execution?: ExecutionValue | null;
  /** Set when this message carries a plan-approval card stack. */
  plan?: PlanApprovalInteraction | null;
  /** The plan card's lifecycle — only "pending" is interactive. */
  planStatus?: InteractionStatus;
}

export interface ChatStreamState {
  messages: ChatStreamMessage[];
  /** Live stage progress for the running turn, or null when idle. */
  progress: TurnProgressState | null;
  /** The workflow a turn authored, for the side panel. Survives RUN_FINISHED —
   *  unlike `progress`, which is exactly when the panel needs to open. */
  openPanel: OpenPanelValue | null;
  /** Next-step chips offered after a turn. Cleared as soon as the user acts. */
  suggestions: SuggestionItem[];
  /** Screens composed during this turn, in the order their pieces arrived.
   *  Live narration for the framed app; dropped when the turn ends, because
   *  the saved spec is then the truth. */
  layouts: LayoutValue[];
  /** A turn-level error surfaced to the user; cleared when the next turn starts. */
  error: string | null;
  /**
   * The "working" indicator: true from the moment the user sends until the turn
   * produces something to look at — the progress card, the first text, or an
   * ending. Deliberately covers the submit round-trip and the gap before the
   * first progress event, so the user is never staring at nothing.
   */
  working: boolean;
  /** True while a turn's stream is open. */
  streaming: boolean;
}

export const initialChatState: ChatStreamState = {
  messages: [],
  progress: null,
  openPanel: null,
  suggestions: [],
  layouts: [],
  error: null,
  working: false,
  streaming: false,
};

/** Stages that identify which route the turn took (everything else is shared). */
const ROUTE_STEPS: ReadonlySet<ProgressStep> = new Set<ProgressStep>([
  "finding_capabilities",
  "building_workflow",
  "running_workflow",
  "gathering_information",
  "authoring_workflow", // legacy persisted turns
]);

export function applyProgress(
  current: TurnProgressState | null,
  step: ProgressStep,
  status: ProgressStatus,
): TurnProgressState {
  const base: TurnProgressState = current ?? { stages: {}, order: [], route: null };
  const stages = { ...base.stages, [step]: status };
  // Stages are sequential, but a nested one (validating, inside authoring) starts
  // before its parent reports done — close earlier ones so only one spinner runs.
  if (status === "active") {
    for (const earlier of base.order) {
      if (earlier !== step && stages[earlier] === "active") stages[earlier] = "done";
    }
  }
  return {
    ...base,
    stages,
    order: base.order.includes(step) ? base.order : [...base.order, step],
    route: ROUTE_STEPS.has(step) ? step : base.route,
    startedAt: base.startedAt ?? Date.now(),
  };
}

/** Folds one TOOL_CALL_* frame into the turn's activity timeline. */
export function applyToolCall(
  current: TurnProgressState | null,
  event: { type: string; toolCallId?: string; toolCallName?: string; delta?: string },
): TurnProgressState | null {
  const base: TurnProgressState = current ?? { stages: {}, order: [], route: null };
  const activities = base.activities ?? [];
  const now = Date.now();
  if (event.type === "TOOL_CALL_START" && event.toolCallId && event.toolCallName) {
    const text = describeToolCall(event.toolCallName, null);
    if (text === null && current === null) return current;
    const stage = base.order.findLast((step) => base.stages[step] === "active") ?? null;
    return {
      ...base,
      startedAt: base.startedAt ?? now,
      // Calls can run side by side; each closes on its own TOOL_CALL_RESULT.
      activities: [
        ...activities,
        { id: event.toolCallId, name: event.toolCallName, args: "", text, stage, at: now, endedAt: null },
      ],
    };
  }
  const index = activities.findIndex((item) => item.id === event.toolCallId);
  if (index < 0) return current;
  const item = activities[index];
  let next: Activity;
  if (event.type === "TOOL_CALL_ARGS") {
    next = { ...item, args: item.args + (event.delta ?? "") };
  } else if (event.type === "TOOL_CALL_END") {
    let args: Record<string, unknown> | null = null;
    try {
      const parsed: unknown = JSON.parse(item.args || "{}");
      if (parsed && typeof parsed === "object") args = parsed as Record<string, unknown>;
    } catch {
      args = null;
    }
    next = { ...item, text: describeToolCall(item.name, args) ?? item.text };
  } else if (event.type === "TOOL_CALL_RESULT") {
    next = { ...item, endedAt: now };
  } else {
    return current;
  }
  return { ...base, activities: activities.with(index, next) };
}

/**
 * Adapt a persisted `MessageOut` into a transcript bubble. `content` is the
 * concatenated text parts; a persisted clarification part becomes the card.
 */
export function fromMessageOut(message: MessageOut): ChatStreamMessage {
  const parts = message.parts as Array<Record<string, unknown>>;
  const content = parts
    .map((part) => (part?.type === "text" ? String(part.text ?? "") : ""))
    .join("");
  const clarification = clarificationFromParts(parts);
  const plan = planFromParts(parts);
  return {
    id: message.id,
    role: message.role === "assistant" ? "assistant" : "user",
    content,
    parts,
    status: (message.status as ChatMessageStatus) ?? "complete",
    clarification: clarification?.items ?? null,
    clarificationAnswered: clarification?.answered ?? false,
    execution: executionFromParts(parts),
    plan: plan?.interaction ?? null,
    planStatus: plan?.status,
  };
}

/** The persisted plan-approval card, with its lifecycle status
 *  (pending/answered/declined/superseded — repository.resolve_pending_card). */
function planFromParts(
  parts: Array<Record<string, unknown>> | undefined,
): { interaction: PlanApprovalInteraction; status: InteractionStatus } | null {
  for (const part of parts ?? []) {
    if (!isRecord(part) || part.type !== "interaction") continue;
    const interaction = asInteraction(part.interaction);
    if (interaction?.kind !== "plan_approval") continue;
    const raw = part.status;
    const status: InteractionStatus =
      raw === "answered" || raw === "declined" || raw === "superseded"
        ? raw
        : "pending";
    return { interaction, status };
  }
  return null;
}


/** The publish/run card as persisted — same `interaction` part, different `kind`. */
function executionFromParts(
  parts: Array<Record<string, unknown>> | undefined,
): ExecutionValue | null {
  for (const part of parts ?? []) {
    if (!isRecord(part) || part.type !== "interaction") continue;
    const value = asExecutionValue(part.interaction);
    if (value) return value;
  }
  return null;
}

/**
 * Read a persisted clarification card out of a message's parts.
 *
 * The backend persists it as `{type:"interaction", interaction:{kind, items}, status}`
 * (services/conversation_service.py::_build_parts).
 */
function clarificationFromParts(
  parts: Array<Record<string, unknown>> | undefined,
): { items: ClarificationItem[]; answered: boolean } | null {
  for (const part of parts ?? []) {
    if (!isRecord(part) || part.type !== "interaction") continue;
    const payload = isRecord(part.interaction) ? part.interaction : null;
    if (!payload || payload.kind !== "clarification") continue;
    if (!Array.isArray(payload.items) || payload.items.length === 0) continue;
    return {
      items: payload.items as ClarificationItem[],
      // Only `pending` is still actionable; anything else (superseded, and
      // `answered` once the backend sets it) renders inert.
      answered: part.status !== "pending",
    };
  }
  return null;
}

/** Optimistically append the user's message the instant they hit send. */
export function addOptimisticUserMessage(
  state: ChatStreamState,
  message: { id: string; content: string },
): ChatStreamState {
  return {
    ...state,
    error: null,
    working: true,
    // The user acted — last turn's chips are stale.
    suggestions: [],
    // A new turn supersedes any still-open card: the backend keeps only one
    // pending clarification per session, so an older one can no longer be answered.
    messages: [
      ...state.messages.map((existing) =>
        existing.clarification && !existing.clarificationAnswered
          ? { ...existing, clarificationAnswered: true }
          : existing,
      ),
      {
        id: message.id,
        role: "user" as const,
        content: message.content,
        status: "complete" as const,
      },
    ],
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}
