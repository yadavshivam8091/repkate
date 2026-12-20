"use client";

/**
 * ExecutionCard — a lifecycle action offered inline in the conversation.
 *
 * Deliberately knows nothing about whether publishing is a good idea. Clicking
 * raises the same `PublishConfirmDialog` the toolbar's Publish button raises,
 * which reads current state and decides what to warn about — a card can sit in
 * the scrollback long after the answer would have changed.
 */

import { Play, Rocket } from "lucide-react";

import type { ExecutionValue } from "@/lib/sdk/contract/agui";
import { Button } from "@/components/ui/button";

const COPY = {
  publish: {
    title: "Ready to publish",
    body: "Take this version live so it starts running on its trigger.",
    cta: "Publish",
    Icon: Rocket,
  },
  run: {
    title: "Run this workflow",
    body: "Run it once now, using the live version.",
    cta: "Run now",
    Icon: Play,
  },
} as const;

export function ExecutionCard({
  execution,
  onExecute,
}: {
  execution: ExecutionValue;
  onExecute?: (action: ExecutionValue["action"]) => void;
}) {
  const { title, body, cta, Icon } = COPY[execution.action];

  return (
    <div className="rounded-2xl bg-surface-container-lowest px-4 py-3.5">
      <p className="text-sm font-medium text-on-surface">{title}</p>
      <p className="mt-1 text-sm text-on-surface-variant">{body}</p>
      <div className="mt-3 flex justify-end">
        <Button
 type="button"
          size="sm"
          className="gap-1.5"
          disabled={!onExecute}
          onClick={() => onExecute?.(execution.action)}
        >
          <Icon />
          {cta}
        </Button>
      </div>
    </div>
  );
}
