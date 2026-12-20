"use client";

/**
 * TurnProgressCard — what the assistant is doing, right now, for THIS turn.
 *
 * Renders from stream state, never persisted. It stays after the turn ends as
 * a one-line receipt on the reply it produced; the next turn's RUN_STARTED
 * clears it.
 *
 * Shape: ONE line that updates in place — the action under way, in plain
 * words, with the time spent — and the full story behind a disclosure: each
 * stage the turn passed through with the actions that ran inside it, timed.
 * Explanations are the assistant's own messages; this card never carries prose.
 */

import { useEffect, useState } from "react";
import { Check, ChevronDown, CircleDashed, Loader2, MessageCircleQuestion } from "lucide-react";

import { formatDurationSeconds } from "@/lib/format";
import {
  PROGRESS_LABELS,
  PROGRESS_SEQUENCE,
  type ProgressStep,
} from "@/lib/sdk/contract/agui";
import { cn } from "@/lib/utils";
import { currentActivity, type Activity, type TurnProgressState } from "../stream/state";

function seconds(from: number, to: number): string {
  return formatDurationSeconds(Math.max(0, Math.round((to - from) / 1000)));
}

/** A clock that ticks once a second while the turn runs, so elapsed times move. */
function useNow(running: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!running) return;
    setNow(Date.now());
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [running]);
  return now;
}

export function TurnProgressCard({ progress }: { progress: TurnProgressState | null }) {
  const now = useNow(Boolean(progress && !progress.settled));
  if (!progress) return null;

  // While streaming: the whole expected sequence for this route, so what's
  // ahead is visible. Once SETTLED: only what actually ran — a resume turn has
  // no intent leg, and a projected-but-never-run stage must not linger dimmed.
  const planned = progress.route ? PROGRESS_SEQUENCE[progress.route] : undefined;
  const seen = progress.order;
  // The intent leg is not a stage the person needs to see — every turn has it,
  // and "understanding your request" is what a model says, not a colleague.
  // While only that is running, the whole card is "Thinking…".
  const stages: ProgressStep[] = (
    planned && !progress.settled
      ? [...planned, ...seen.filter((step) => !planned.includes(step))]
      : seen
  ).filter((step) => step !== "understanding_request");
  const thinking =
    !progress.settled &&
    (stages.length === 0 || stages.every((step) => progress.stages[step] === undefined));
  // A settled turn that only classified (a greeting, a one-line answer) has
  // nothing worth a receipt.
  if (stages.length === 0 && !thinking) return null;

  const doneCount = stages.filter((step) => progress.stages[step] === "done").length;
  const needsInfo = stages.some((step) => progress.stages[step] === "needs_info");
  const percent = stages.length ? Math.round((doneCount / stages.length) * 100) : 0;
  const currentIndex = stages.findIndex(
    (step) => progress.stages[step] === "active" || progress.stages[step] === "needs_info",
  );
  const position = currentIndex >= 0 ? currentIndex + 1 : doneCount;
  // Never "Done" while the turn is still streaming.
  const complete = currentIndex < 0 && doneCount === stages.length && Boolean(progress.settled);
  const running = !complete && !needsInfo;

  const activities = (progress.activities ?? []).filter((item) => item.text);
  const active = running ? currentActivity(progress) : null;
  const stageNow = currentIndex >= 0 ? stages[currentIndex] : null;
  const end = progress.endedAt ?? now;
  const elapsed = progress.startedAt ? seconds(progress.startedAt, end) : null;

  // The one line: the action under way when there is one, else the stage.
  const headline = thinking
    ? "Thinking"
    : needsInfo
      ? PROGRESS_LABELS[stageNow ?? stages[0]]
      : complete
        ? activities.length > 0
          ? `Done · ${activities.length} action${activities.length === 1 ? "" : "s"}`
          : `Done · ${stages.length} step${stages.length === 1 ? "" : "s"}`
        : active?.text ?? (stageNow ? PROGRESS_LABELS[stageNow] : "Adding it to your app");
  // Where that action sits, in small type — only when the headline is an action.
  const eyebrow = active && stageNow ? PROGRESS_LABELS[stageNow] : null;

  return (
    <details
      role="status"
      aria-live="polite"
      className="group rounded-2xl bg-surface-container-lowest px-4 py-2.5"
    >
      <summary className="flex cursor-pointer list-none flex-col gap-0.5 text-sm [&::-webkit-details-marker]:hidden">
        <span className="flex items-center gap-2.5">
          <span className="flex size-4 shrink-0 items-center justify-center">
            {complete ? (
              <span className="flex size-4 items-center justify-center rounded-full bg-emerald-500/15">
                <Check className="size-2.5 text-emerald-600" strokeWidth={3} />
              </span>
            ) : needsInfo ? (
              <MessageCircleQuestion className="size-4 text-amber-600" />
            ) : (
              <Loader2 className="size-4 animate-spin text-primary" />
            )}
          </span>
          <span
            key={headline}
            className={cn(
              "min-w-0 flex-1 truncate motion-safe:animate-in motion-safe:fade-in motion-safe:duration-300",
              complete ? "text-on-surface-variant" : "font-medium text-on-surface",
              needsInfo && "text-amber-700 dark:text-amber-500",
            )}
          >
            {headline}
            {running ? <Dots /> : null}
          </span>
          {elapsed && !thinking ? (
            <span className="shrink-0 text-xs tabular-nums text-on-surface-variant/70">{elapsed}</span>
          ) : null}
          <ChevronDown
            className="size-3.5 shrink-0 text-on-surface-variant/60 transition-transform group-open:rotate-180"
            aria-hidden
          />
        </span>
        {eyebrow ? (
          <span className="block truncate pl-[26px] text-xs text-on-surface-variant">
            {eyebrow} · {position} of {stages.length}
          </span>
        ) : null}
      </summary>

      {/* Slim overall bar — the at-a-glance read before you scan the stages. */}
      <div
        className="mt-2.5 h-1 overflow-hidden rounded-full bg-on-surface/8"
        role="progressbar"
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div
          className={cn(
            "h-full rounded-full transition-[width] duration-500 ease-out",
            needsInfo ? "bg-amber-500/70" : "bg-primary/70",
          )}
          style={{ width: `${percent}%` }}
        />
      </div>

      <ol className="mt-3">
        {stages.map((step, index) => {
          const status = progress.stages[step];
          const isLast = index === stages.length - 1;
          const done = status === "done";
          const isActive = status === "active";
          const asking = status === "needs_info";
          const pending = status === undefined;
          // Actions ride the stage they ran in; ones from the intent leg (which
          // has no row) join the first stage.
          const rows = activities.filter(
            (item) => item.stage === step || (index === 0 && !stages.includes(item.stage as ProgressStep)),
          );

          return (
            <li key={step} className="flex gap-3">
              <div className="flex flex-col items-center">
                <span className="flex size-5 shrink-0 items-center justify-center">
                  {done ? (
                    <span className="flex size-4 items-center justify-center rounded-full bg-emerald-500/15">
                      <Check className="size-2.5 text-emerald-600" strokeWidth={3} />
                    </span>
                  ) : isActive ? (
                    <Loader2 className="size-4 animate-spin text-primary" />
                  ) : asking ? (
                    <MessageCircleQuestion className="size-4 text-amber-600" />
                  ) : (
                    <CircleDashed className="size-4 text-outline/50" />
                  )}
                </span>
                {!isLast ? (
                  <span
                    aria-hidden
                    className={cn(
                      "w-px flex-1 transition-colors duration-500",
                      done ? "bg-emerald-500/25" : "bg-outline/15",
                    )}
                  />
                ) : null}
              </div>

              <div
                className={cn(
                  "min-w-0 flex-1 pb-3 text-sm leading-5 transition-colors duration-300",
                  pending && "text-on-surface-variant/40",
                  done && "text-on-surface-variant",
                  isActive && "font-medium text-on-surface",
                  asking && "font-medium text-amber-700 dark:text-amber-500",
                  isLast && "pb-0",
                )}
              >
                {PROGRESS_LABELS[step]}
                {rows.length > 0 ? (
                  <ul className="mt-1 flex flex-col gap-0.5 text-xs font-normal text-on-surface-variant">
                    {rows.map((item) => (
                      <ActivityRow key={item.id} item={item} now={now} />
                    ))}
                  </ul>
                ) : null}
              </div>
            </li>
          );
        })}
      </ol>
    </details>
  );
}

/** One action: what it did, and how long it took (ticking while it runs). */
function ActivityRow({ item, now }: { item: Activity; now: number }) {
  const live = item.endedAt === null;
  return (
    <li className="flex items-baseline gap-2">
      <span className={cn("min-w-0 flex-1 truncate", live && "text-on-surface")}>{item.text}</span>
      <span className="shrink-0 tabular-nums text-on-surface-variant/60">
        {seconds(item.at, item.endedAt ?? now)}
      </span>
    </li>
  );
}

/** "…" that breathes, one dot at a time — the only motion on the line, so it
 *  reads as alive without a spinner competing beside the text. */
function Dots() {
  return (
    <span aria-hidden className="ml-0.5 inline-flex">
      {[0, 1, 2].map((index) => (
        <span
          key={index}
          className="animate-pulse motion-reduce:animate-none"
          style={{ animationDelay: `${index * 180}ms` }}
        >
          .
        </span>
      ))}
    </span>
  );
}
