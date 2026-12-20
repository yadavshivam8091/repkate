"use client";

/** Next-step pills ← CUSTOM{name:"suggestions"} (state.suggestions). */

import { Sparkles } from "lucide-react";

import type { SuggestionItem } from "@/lib/sdk/contract/agui";

export function SuggestionChips({
  items,
  onPick,
}: {
  items: SuggestionItem[];
  // The whole item, not just the text — the chip's metadata rides back with it.
  onPick: (item: SuggestionItem) => void;
}) {
  if (items.length === 0) return null;
  return (
    <div className="flex flex-wrap gap-2 pt-1">
      {items.slice(0, 4).map((item) => (
        <button
          key={item.id}
          type="button"
          onClick={() => onPick(item)}
          className="inline-flex items-center gap-1.5 rounded-full border border-outline-variant/60 bg-surface-container-low px-3 py-1.5 text-xs text-on-surface transition-colors hover:border-primary hover:bg-primary/5"
        >
          <Sparkles className="size-3 text-primary" />
          {item.prompt}
        </button>
      ))}
    </div>
  );
}
