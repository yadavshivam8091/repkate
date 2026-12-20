"use client";

/**
 * Generic chat status layer — ALL "what shows around the messages" decisions
 * live here, so the pane renders declaratively with zero inline conditionals:
 *
 *   <ConnectionBanner connected ready />         transport strip (top)
 *   <ChatStatusArea …facts />                    below-thread area (bottom)
 *
 * ChatStatusArea owns the below-thread area: the working indicator, with errors
 * appended. Progress and clarification cards render INLINE (they have a real
 * chronological position; this area is only ever "the very end of the thread").
 * Reused by every chat surface (build session, control-plane chat) — new
 * conditions belong HERE, not in panes.
 */

import { AlertCircle, Loader2, XIcon } from "lucide-react";

import type { SuggestionItem } from "@/lib/sdk/contract/agui";

import { SuggestionChips } from "./suggestion-chips";

export function Dot({ delay = "0ms" }: { delay?: string }) {
  return (
    <span
      className="size-1.5 animate-bounce rounded-full bg-on-surface-variant/60"
      style={{ animationDelay: delay }}
    />
  );
}

/**
 * The turn is alive but has nothing to show yet — covers send→first-frame and
 * RUN_STARTED→first progress stage. Once a stage arrives, the progress card
 * takes over the narration and this disappears.
 *
 * Shimmering label + trailing dots, the pattern chat assistants use. The sweep
 * reuses the `thinking-shimmer` keyframe already defined in globals.css
 * (written for exactly this and otherwise unused). Neither assistant-ui nor
 * shadcn ships a working/thinking element — assistant-ui only has
 * reasoning-CONTENT primitives, and shadcn only has a generic pulse Skeleton.
 */
export function WorkingIndicator({ label = "Working" }: { label?: string }) {
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-1.5 px-1 py-1.5 text-sm"
    >
      <span
        className="bg-clip-text text-transparent motion-reduce:animate-none motion-reduce:text-on-surface-variant"
        style={{
          backgroundImage:
            "linear-gradient(90deg, var(--color-on-surface-variant) 40%, var(--color-on-surface) 50%, var(--color-on-surface-variant) 60%)",
          backgroundSize: "200% 100%",
          animation: "thinking-shimmer 2s linear infinite",
        }}
      >
        {label}
      </span>
      <span className="flex items-center gap-1" aria-hidden>
        <Dot />
        <Dot delay="150ms" />
        <Dot delay="300ms" />
      </span>
    </div>
  );
}

/** Transport strip: shows "reconnecting" only after a REAL drop (never on the
 *  initial connect) — that first-connect grace lives here, not in panes. */
export function ConnectionBanner({
  connected,
  ready,
  hasConnectedOnce,
}: {
  connected: boolean;
  ready: boolean;
  /** Pane-tracked "was ever connected" (state must survive banner unmounts). */
  hasConnectedOnce: boolean;
}) {
  if (!ready || !hasConnectedOnce || connected) return null;
  return (
    <div className="flex shrink-0 items-center justify-center gap-2 bg-amber-500/10 px-4 py-1.5 text-[11px] font-medium text-amber-700">
      <Loader2 className="size-3 animate-spin" />
      Connection lost — reconnecting…
    </div>
  );
}

export function ChatErrorCard({
  message,
  onRetry,
}: {
  message: string;
  /** Never a dead end — one click re-asks instead of retyping the request. */
  onRetry?: () => void;
}) {
  return (
    <div className="flex items-start gap-2.5 rounded-xl bg-destructive/5 px-3.5 py-3 text-sm text-destructive">
      <AlertCircle className="mt-0.5 size-4 shrink-0" />
      <div className="min-w-0 flex-1">
        <p className="font-medium">Something went wrong</p>
        <p className="mt-0.5 text-xs text-destructive/80">{message}</p>
        {onRetry ? (
          <button
            type="button"
            onClick={onRetry}
            className="mt-1.5 text-xs font-medium text-destructive underline underline-offset-2 hover:text-destructive/80"
          >
            Retry
          </button>
        ) : null}
      </div>
    </div>
  );
}

/** Text typed mid-reply, shown where it will land: the user's side, next in line. */
export function QueuedMessage({ text, onRemove }: { text: string; onRemove?: () => void }) {
  return (
    <div className="flex justify-end">
      <div className="max-w-[92%] rounded-2xl rounded-br-sm border border-dashed border-primary/40 px-3.5 py-2.5 text-sm text-on-surface-variant">
        <p className="whitespace-pre-wrap">{text}</p>
        <div className="mt-1 flex items-center justify-end gap-1.5 text-[11px]">
          Queued · sends when this reply ends
          {onRemove ? (
            <button
              type="button"
              onClick={onRemove}
              aria-label="Remove queued message"
              className="opacity-70 hover:opacity-100"
            >
              <XIcon className="size-3" />
            </button>
          ) : null}
        </div>
      </div>
    </div>
  );
}

interface ChatStatusAreaProps {
  /** True from the moment a message is sent until the turn has something to
   *  show (its first progress stage, or the first text) — set at dispatch time,
   *  so it covers the request round-trip itself, not just the gap after it. */
  working: boolean;
  suggestions: SuggestionItem[];
  error: string | null;
  /** Starts a turn from the chip — its prompt as the message, its metadata alongside. */
  onPick: (item: SuggestionItem) => void;
  onRetry?: (() => void) | null;
  queued?: string | null;
  onClearQueued?: () => void;
}

export function ChatStatusArea({
  working,
  suggestions,
  error,
  onPick,
  onRetry,
  queued,
  onClearQueued,
}: ChatStatusAreaProps) {
  // The chat must never look dead while something is in flight. Once the turn
  // reports a stage, the progress card takes over the narration and the reducer
  // clears `working` — so the two never show at once.
  return (
    <>
      {working && !error ? <WorkingIndicator /> : null}
      {suggestions.length > 0 ? (
        <SuggestionChips items={suggestions} onPick={onPick} />
      ) : null}
      {error ? <ChatErrorCard message={error} onRetry={onRetry ?? undefined} /> : null}
      {queued ? <QueuedMessage text={queued} onRemove={onClearQueued} /> : null}
    </>
  );
}
