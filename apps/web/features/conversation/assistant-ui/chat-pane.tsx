"use client";

/**
 * Chat UI on assistant-ui ExternalStoreRuntime. Our reducer is the single source
 * of truth; this pane mirrors state into the runtime via convertMessage.
 */

import { createContext, useContext, useMemo, useState } from "react";
import { XIcon } from "lucide-react";
import { Streamdown } from "streamdown";
import {
  ActionBarPrimitive,
  AssistantRuntimeProvider,
  MessagePrimitive,
  ThreadPrimitive,
  useExternalStoreRuntime,
  useMessage,
  type AppendMessage,
  type DataMessagePartComponent,
  type TextMessagePartComponent,
  type ThreadMessageLike,
} from "@assistant-ui/react";
import {
  CheckIcon,
  CopyIcon,
  DownloadIcon,
  ThumbsDownIcon,
  ThumbsUpIcon,
} from "lucide-react";
import type { ClarificationItem, ExecutionValue } from "@/lib/sdk/contract/agui";
import type { SuggestionItem } from "@/lib/sdk/contract/agui";
import type {
  CardResponse,
  InteractionStatus,
  PlanApprovalInteraction,
} from "@/lib/sdk/contract/interactions";
import { RichComposer } from "@/features/workflow/create/composer/rich-composer";
import type { IntentMode } from "@/features/workflow/create/composer/parts";
import { cn } from "@/lib/utils";
import { TooltipIconButton } from "@/components/assistant-ui/tooltip-icon-button";
import {
  ChatStatusArea,
  ClarificationCard,
  Dot,
  ExecutionCard,
  PlanCardStack,
  TurnProgressCard,
} from "../components";
import { CompactPartCard } from "@/features/plan-card/plan-card";
import type { PartTrial } from "@/features/apps/build/use-part-trial";
import type { PlanChange } from "@/lib/sdk/contract/interactions";
import type { ChatStreamMessage, TurnProgressState } from "../stream/state";
import type { UseChatStream } from "../stream/use-chat-stream";

// ── Composite message model fed to the external store ───────────────────────
type UIMsg =
  | { kind: "user"; id: string; text: string }
  | {
      kind: "assistant";
      id: string;
      status: ChatStreamMessage["status"];
      text: string;
      clarification: ClarificationItem[] | null;
      clarificationAnswered: boolean;
      execution: ExecutionValue | null;
      plan: PlanApprovalInteraction | null;
      planStatus: InteractionStatus;
      /** This turn's stage progress, rendered above the reply it produced. */
      progress: TurnProgressState | null;
    };

/** `progress` rides the LAST message when that's the assistant — the turn it
 *  describes. Once a new turn starts the last message is the user's again, so it
 *  detaches and the pane renders it at the end instead. */
function compose(
  messages: ChatStreamMessage[],
  progress: TurnProgressState | null,
): UIMsg[] {
  const out: UIMsg[] = [];
  for (const message of messages) {
    if (message.role === "user") {
      out.push({ kind: "user", id: message.id, text: message.content });
      continue;
    }
    const clarification = message.clarification ?? null;
    const execution = message.execution ?? null;
    const plan = message.plan ?? null;
    // Skip persisted rows with no visible content, unless still streaming.
    if (
      !message.content &&
      !clarification &&
      !execution &&
      !plan &&
      message.status !== "streaming" &&
      message.status !== "interrupted"
    ) {
      continue;
    }
    out.push({
      kind: "assistant",
      id: message.id,
      status: message.status,
      text: message.content,
      clarification,
      clarificationAnswered: message.clarificationAnswered ?? false,
      execution,
      plan,
      planStatus: message.planStatus ?? "pending",
      progress: null,
    });
  }
  // Attach ONLY to an assistant message from the turn now running — i.e. one
  // that comes after the last user message. Attaching to `out.at(-1)` alone
  // pinned the live card to the PREVIOUS turn's bubble, so it rendered above
  // the message the user had just sent.
  const last = out[out.length - 1];
  if (progress && last?.kind === "assistant") {
    out[out.length - 1] = { ...last, progress };
  }
  return out;
}

type ClarificationData = {
  items: ClarificationItem[];
  answered: boolean;
};

type PlanData = {
  interaction: PlanApprovalInteraction;
  status: InteractionStatus;
};

type AssistantPart =
  | { type: "text"; text: string }
  | { type: "data-clarification"; data: ClarificationData }
  | { type: "data-progress"; data: TurnProgressState }
  | { type: "data-execution"; data: ExecutionValue }
  | { type: "data-plan"; data: PlanData };

function convertMessage(m: UIMsg): ThreadMessageLike {
  if (m.kind === "user") {
    return { role: "user", id: m.id, content: [{ type: "text", text: m.text }] };
  }
  const content: AssistantPart[] = [];
  // ONE ask at a time: the question is what the plan is waiting on, so the
  // plan card holds until it is answered.
  const asking = Boolean(m.clarification) && !m.clarificationAnswered;

  // Reading order: what it is DOING, then what it SAYS, then what it ASKS OF
  // YOU. The sentence introducing a card used to render underneath it, so a
  // turn read question-card → plan-card → the line that set both up.
  if (m.progress) content.push({ type: "data-progress", data: m.progress });
  if (m.text) content.push({ type: "text", text: m.text });
  if (m.clarification) {
    content.push({
      type: "data-clarification",
      data: { items: m.clarification, answered: m.clarificationAnswered },
    });
  }
  if (m.execution) content.push({ type: "data-execution", data: m.execution });
  if (m.plan && !asking) {
    content.push({
      type: "data-plan",
      data: { interaction: m.plan, status: m.planStatus },
    });
  }
  return {
    role: "assistant",
    id: m.id,
    status:
      m.status === "streaming"
        ? { type: "running" }
        : m.status === "interrupted"
          ? { type: "incomplete", reason: "cancelled" }
          : { type: "complete", reason: "stop" },
    content,
  };
}

// ── Part renderers ───────────────────────────────────────────────────────────
const AssistantText: TextMessagePartComponent = ({ text, status }) => {
  const streaming = status?.type === "running";
  if (!text)
    return streaming ? (
      <div className="flex justify-start">
        <div className="flex gap-1 px-1 py-2">
          <Dot /> <Dot delay="150ms" /> <Dot delay="300ms" />
        </div>
      </div>
    ) : null;
  return (
    <div className="flex justify-start">
      <div className="chat-md max-w-[92%] px-1 py-1 text-sm text-on-surface">
        <Streamdown>{text}</Streamdown>
        {streaming ? (
          <span className="ml-0.5 inline-block animate-pulse text-on-surface-variant">
            ▍
          </span>
        ) : null}
      </div>
    </div>
  );
};

const UserText: TextMessagePartComponent = ({ text }) => (
  <div className="flex justify-end">
    <div className="chat-md max-w-[92%] rounded-2xl rounded-br-sm bg-primary/10 px-3.5 py-2.5 text-sm text-on-surface">
      <Streamdown>{text}</Streamdown>
    </div>
  </div>
);

// The data-part renderer has no route to props from AssistantChatPane other than
// assistant-ui's own part props, so the submit handler is threaded via context.
const AnswerContext = createContext<(text: string) => void>(() => {});

const ClarificationDataPart: DataMessagePartComponent<ClarificationData> = ({
  data,
}) => {
  const onAnswer = useContext(AnswerContext);
  return (
    <ClarificationCard
      items={data.items}
      answered={data.answered}
      onAnswer={onAnswer}
    />
  );
};

const ProgressDataPart: DataMessagePartComponent<TurnProgressState> = ({ data }) => (
  <TurnProgressCard progress={data} />
);

// Same reason as AnswerContext: a data-part renderer gets no props of ours.
const ExecuteContext = createContext<((action: ExecutionValue["action"]) => void) | undefined>(
  undefined,
);

const ExecutionDataPart: DataMessagePartComponent<ExecutionValue> = ({ data }) => (
  <ExecutionCard execution={data} onExecute={useContext(ExecuteContext)} />
);

// Plan cards: respond = one CardResponse folded from every field edit.
const PlanContext = createContext<{
  respond: (response: CardResponse, summary: string) => void;
  answeredLocally: ReadonlySet<string>;
  /** tool_call_id → the operations the user actually approved. The live plan
   *  object still carries the ORIGINAL proposal (only the persisted card is
   *  rewritten), so without this a resolved card shows pre-answer blanks. */
  answeredOperations: ReadonlyMap<string, PlanApprovalInteraction["operations"]>;
  /** Names what a card sets up, from its `target` — only app conversations
   *  pass one, so every other surface's cards render exactly as before. */
  describeTarget?: (interaction: PlanApprovalInteraction) => string | null;
  /** An app plan's closing step, provided by the app screen only. */
  openConnectors?: () => void;
  /** The part card currently pending under an answered app plan: rendered
   *  inside that plan's checklist row, hidden at its own message. */
  nested?: { interaction: PlanApprovalInteraction; status: InteractionStatus } | null;
  /** True once an app plan has been answered: part cards then belong to its
   *  checklist, and a settled one leaves no card of its own behind. */
  partsInChecklist?: boolean;
  /** A skipped part's second chance — sends the retry as the next message. */
  retryPart?: (name: string) => void;
  /** Runs a built part once before it is switched on; resolves with how it went. */
  tryPart?: (name: string) => Promise<PartTrial>;
  /** Picks a cut-short build up again. */
  continueBuild?: (parts: PlanChange[]) => void;
  /** The app is switched on. */
  appLive?: boolean;
}>({
  respond: () => {},
  answeredLocally: new Set(),
  answeredOperations: new Map(),
});

const PlanDataPart: DataMessagePartComponent<PlanData> = ({ data }) => {
  const {
    respond,
    answeredLocally,
    answeredOperations,
    describeTarget,
    openConnectors,
    nested,
    partsInChecklist,
    retryPart,
    tryPart,
    continueBuild,
    appLive,
  } = useContext(PlanContext);
  const status =
    data.status === "pending" && answeredLocally.has(data.interaction.tool_call_id)
      ? "answered"
      : data.status;
  // The part card lives inside the checklist row it belongs to, not as a
  // second box below it — and once settled, the row IS the receipt. A part
  // added after the plan finished has no row: it stands alone, in the same
  // compact form, and leaves only the reply line behind once answered.
  if (nested && data.interaction.tool_call_id === nested.interaction.tool_call_id) return null;
  if (partsInChecklist && data.interaction.target?.kind === "workflow") {
    return status === "pending" ? (
      <CompactPartCard interaction={data.interaction} onRespond={respond} />
    ) : null;
  }
  const approvedOps = answeredOperations.get(data.interaction.tool_call_id);
  // Clearing `missing` too — otherwise buildSections still emits the stale empty field.
  const interaction = approvedOps
    ? { ...data.interaction, operations: approvedOps, missing: [] }
    : data.interaction;
  return (
    <PlanCardStack
      interaction={interaction}
      status={status}
      onRespond={respond}
      targetLabel={describeTarget?.(interaction) ?? null}
      onOpenConnectors={openConnectors}
      onRetryPart={retryPart}
      onTryPart={tryPart}
      onContinueBuild={continueBuild}
      appLive={appLive}
      nested={
        interaction.target?.kind === "app" && nested
          ? { ...nested, onRespond: respond }
          : undefined
      }
    />
  );
};

// ── Message wrappers ─────────────────────────────────────────────────────────
function UserMessage() {
  return (
    <MessagePrimitive.Root>
      <MessagePrimitive.Parts components={{ Text: UserText }} />
    </MessagePrimitive.Root>
  );
}

function AssistantMessage() {
  return (
    <MessagePrimitive.Root>
      <div className="flex flex-col gap-2">
        <MessagePrimitive.Parts
          components={{
            Text: AssistantText,
            data: {
              by_name: {
                clarification: ClarificationDataPart,
                progress: ProgressDataPart,
                execution: ExecutionDataPart,
                plan: PlanDataPart,
              },
            },
            Empty: () => null,
          }}
          unstable_showEmptyOnNonTextEnd={false}
        />
        <InterruptedBadge />
        <AssistantActionBar />
      </div>
    </MessagePrimitive.Root>
  );
}

function AssistantActionBar() {
  // Plain local component state — no runtime coupling, no BE call.
  const [feedback, setFeedback] = useState<"positive" | "negative" | null>(null);
  return (
    <ActionBarPrimitive.Root
      hideWhenRunning
      autohide="not-last"
      className="ms-3.5 flex items-center gap-1 text-on-surface-variant"
    >
      <ActionBarPrimitive.Copy asChild>
        <TooltipIconButton tooltip="Copy">
          <MessagePrimitive.If copied>
            <CheckIcon className="size-3.5 animate-in zoom-in-50 fade-in duration-200 ease-out" />
          </MessagePrimitive.If>
          <MessagePrimitive.If copied={false}>
            <CopyIcon className="size-3.5 animate-in zoom-in-75 fade-in duration-150" />
          </MessagePrimitive.If>
        </TooltipIconButton>
      </ActionBarPrimitive.Copy>
      <TooltipIconButton
        tooltip="Good response"
        onClick={() => setFeedback((f) => (f === "positive" ? null : "positive"))}
      >
        <ThumbsUpIcon
          className={cn(
            "size-3.5",
            feedback === "positive" && "fill-current text-primary",
          )}
        />
      </TooltipIconButton>
      <TooltipIconButton
        tooltip="Bad response"
        onClick={() => setFeedback((f) => (f === "negative" ? null : "negative"))}
      >
        <ThumbsDownIcon
          className={cn(
            "size-3.5",
            feedback === "negative" && "fill-current text-destructive",
          )}
        />
      </TooltipIconButton>
      <ActionBarPrimitive.ExportMarkdown asChild filename="repkate-chat-message.md">
        <TooltipIconButton tooltip="Export as Markdown">
          <DownloadIcon className="size-3.5" />
        </TooltipIconButton>
      </ActionBarPrimitive.ExportMarkdown>
    </ActionBarPrimitive.Root>
  );
}

function InterruptedBadge() {
  const status = useMessage((m) => m.status);
  if (status?.type !== "incomplete" || status.reason !== "cancelled")
    return null;
  return (
    <div className="px-1 text-[11px] italic text-on-surface-variant">
      Response interrupted
    </div>
  );
}

// ── The pane ─────────────────────────────────────────────────────────────────
interface AssistantChatPaneProps {
  messages: ChatStreamMessage[];
  /** Stage progress for the current turn; rides that turn's assistant message. */
  progress: TurnProgressState | null;
  suggestions: SuggestionItem[];
  /** True while the turn has nothing to show yet — drives the working indicator. */
  working: boolean;
  /** True while a turn's stream is open. */
  streaming: boolean;
  centered: boolean;
  error: string | null;
  onSubmit: (text: string, metadata?: Record<string, unknown>) => void;
  /** Raises the publish/run confirmation. Absent → the card's button is inert. */
  onExecute?: (action: ExecutionValue["action"]) => void;
  /** Rendered instead of the (empty) thread until the first message exists. */
  welcome?: React.ReactNode;
  /** Which composer mode to open in, carried from the create page. */
  initialMode?: IntentMode;
  /** Names what a plan card sets up, from its `target` — passed only by app
   *  conversations, where one thread writes several artifacts. */
  describePlanTarget?: (interaction: PlanApprovalInteraction) => string | null;
  /** App conversations only: where "Connect & switch on" takes the person. */
  onOpenConnectors?: () => void;
  /** App conversations only: runs a built part once and reports how it went. */
  onTryPart?: (name: string) => Promise<PartTrial>;
  onContinueBuild?: (parts: PlanChange[]) => void;
  appLive?: boolean;
  /** Pinned above the thread — an app build's phase strip. */
  header?: React.ReactNode;
  /** What the next sentence is about, when the person clicked something rather
   *  than typed. Named here so a message aimed at one step cannot silently be
   *  read as a message about the whole thing. */
  scope?: string | null;
  onClearScope?: () => void;
  /** Words put into the composer for the person to finish. */
  prefill?: { text: string; key: number } | null;
  /** The running turn's controls: held text, Stop, Retry. */
  turn?: Pick<UseChatStream, "queued" | "clearQueued" | "stop" | "retry">;
}

export function AssistantChatPane({
  messages,
  progress,
  suggestions,
  working,
  streaming,
  centered,
  error,
  onSubmit,
  onExecute,
  welcome,
  initialMode,
  describePlanTarget,
  onOpenConnectors,
  onTryPart,
  onContinueBuild,
  appLive,
  header,
  scope,
  onClearScope,
  prefill,
  turn,
}: AssistantChatPaneProps) {
  const composed = useMemo(() => compose(messages, progress), [messages, progress]);

  // ── Plan card wiring ──
  // Responded-locally set makes the card inert the instant it's acted on,
  // before the persisted status catches up on reload.
  const [respondedPlans, setRespondedPlans] = useState<ReadonlySet<string>>(new Set());
  const [answeredOperations, setAnsweredOperations] = useState<
    ReadonlyMap<string, PlanApprovalInteraction["operations"]>
  >(new Map());
  const appPlanAt = useMemo(
    () =>
      messages.findLastIndex(
        (m) => m.plan?.target?.kind === "app" && (m.planStatus ?? "pending") === "answered",
      ),
    [messages],
  );
  const nested = useMemo(() => {
    if (appPlanAt < 0) return null;
    // Only while the checklist has a row to hold it — a part added after the
    // plan finished renders at its own message instead.
    const parts = (messages[appPlanAt]?.plan?.changes ?? []).filter((change) => change.kind === "part");
    if (!parts.some((change) => !change.status || change.status === "building")) return null;
    // Persisted status lags a running turn: a card answered a moment ago is
    // still "pending" server-side until the turn ends, so the local record of
    // what was answered counts too — otherwise the old card lingers in the row
    // while the next part is being composed.
    const part = messages
      .slice(appPlanAt + 1)
      .findLast(
        (m) =>
          m.plan?.target?.kind === "workflow" &&
          (m.planStatus ?? "pending") === "pending" &&
          !respondedPlans.has(m.plan.tool_call_id),
      );
    return part?.plan ? { interaction: part.plan, status: "pending" as const } : null;
  }, [messages, appPlanAt, respondedPlans]);
  // The next part is waiting for a yes or a skip: that card is the way on, so
  // the checklist offers no second one.
  const awaitingNext = useMemo(
    () =>
      appPlanAt >= 0 &&
      messages
        .slice(appPlanAt + 1)
        .some(
          (m) =>
            m.plan?.target?.kind === "part" &&
            (m.planStatus ?? "pending") === "pending" &&
            !respondedPlans.has(m.plan.tool_call_id),
        ),
    [messages, appPlanAt, respondedPlans],
  );
  const planContext = useMemo(
    () => ({
      nested,
      partsInChecklist: appPlanAt >= 0,
      retryPart: (name: string) =>
        onSubmit(
          `Try another way to set up '${name}' — use only what is available and tell me what you left out.`,
        ),
      respond: (response: CardResponse, summary: string) => {
        setRespondedPlans((current) => new Set(current).add(response.tool_call_id));
        if (response.approved && response.operations) {
          setAnsweredOperations((current) =>
            new Map(current).set(response.tool_call_id, response.operations!),
          );
        }
        onSubmit(summary, { card_response: response });
      },
      answeredLocally: respondedPlans,
      answeredOperations,
      describeTarget: describePlanTarget,
      openConnectors: onOpenConnectors,
      tryPart: onTryPart,
      continueBuild: awaitingNext ? undefined : onContinueBuild,
      appLive,
    }),
    [
      onSubmit,
      respondedPlans,
      answeredOperations,
      describePlanTarget,
      onOpenConnectors,
      onTryPart,
      onContinueBuild,
      appLive,
      nested,
      appPlanAt,
      awaitingNext,
    ],
  );
  // Attached to the last assistant message, or standing alone before one exists.
  const attachedProgress = composed[composed.length - 1]?.kind === "assistant";
  const runtime = useExternalStoreRuntime<UIMsg>({
    messages: composed,
    isRunning: streaming,
    convertMessage,
    // Fallback only — our tiptap composer calls onSubmit directly, so the reducer
    // remains the lone optimistic owner. Kept correct in case anything appends.
    onNew: async (m: AppendMessage) => {
      const part = m.content.find((p) => p.type === "text");
      if (part && "text" in part && part.text) onSubmit(part.text);
    },
  });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <AnswerContext.Provider value={onSubmit}>
        <ExecuteContext.Provider value={onExecute}>
        <PlanContext.Provider value={planContext}>
        <div
          className={cn(
            "flex min-h-0 flex-col",
            centered ? "h-full w-full" : "h-full w-full flex-1",
          )}
        >
          <ThreadPrimitive.Root className="flex min-h-0 flex-1 flex-col">
            {header}
            <ThreadPrimitive.Viewport className="flex min-h-0 flex-1 flex-col overflow-y-auto">
              <div
                className={cn(
                  "flex w-full flex-col gap-4 py-6",
                  centered ? "mx-auto max-w-2xl px-5" : "px-4",
                )}
              >
                <ThreadPrimitive.Messages
                  components={{ UserMessage, AssistantMessage }}
                />
                {/* Welcome is chit-chat furniture: it goes the moment a turn
                    starts and never returns once authoring has begun (the
                    parent stops passing it). Progress is live narration, so it
                    only ever renders while a turn is running. */}
                {welcome && !working && !streaming ? welcome : null}
                {/* Trailing only while the turn runs and no reply exists yet to
                    carry it; a settled card rides its reply, never the user's
                    next message. */}
                {attachedProgress || !(working || streaming) ? null : (
                  <TurnProgressCard progress={progress} />
                )}
                <ChatStatusArea
                  working={working}
                  suggestions={suggestions}
                  error={error}
                  onPick={(item) => onSubmit(item.prompt, item.metadata)}
                  onRetry={turn?.retry}
                  queued={turn?.queued}
                  onClearQueued={turn?.clearQueued}
                />
              </div>
            </ThreadPrimitive.Viewport>
          </ThreadPrimitive.Root>

          <div className={cn("shrink-0 pb-6", centered ? "px-4" : "px-4 pb-4")}>
            <div className={cn(centered && "mx-auto w-full max-w-2xl")}>
                  {scope ? (
                    <div className="mb-1.5 flex w-fit items-center gap-1.5 rounded-full border border-primary/40 bg-primary/10 px-2.5 py-1 text-xs text-primary">
                      chatting about: {scope}
                      <button
                        type="button"
                        onClick={onClearScope}
                        aria-label="Talk about the whole thing again"
                        className="opacity-70 hover:opacity-100"
                      >
                        <XIcon className="size-3" />
                      </button>
                    </div>
                  ) : null}
                  <RichComposer
                    onSubmit={onSubmit}
                    onStop={working || streaming ? turn?.stop : undefined}
                    floating
                    modes
                    initialMode={initialMode}
                    // The placeholder restates the target: a scope that only
                    // shows as a small chip is one you will forget you set.
                    placeholder={
                      scope ? `Change ${scope}…` : "Ask Lavanya, or describe a change…"
                    }
                    prefill={prefill}
                  />
            </div>
          </div>
        </div>
        </PlanContext.Provider>
        </ExecuteContext.Provider>
      </AnswerContext.Provider>
    </AssistantRuntimeProvider>
  );
}
