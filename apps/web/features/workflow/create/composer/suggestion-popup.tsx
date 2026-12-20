"use client"

import type { CSSProperties } from "react"

import { ConnectorIcon } from "@/components/ui/connector-icon"
import type { SuggestionItem } from "@/features/workflow/suggestion-engine"
import { cn } from "@/lib/utils"

type SuggestionPopupProps = {
  items: SuggestionItem[]
  selected: number
  style: CSSProperties
  onSelect: (item: SuggestionItem) => void
  onHover: (index: number) => void
}

export function SuggestionPopup({ items, selected, style, onSelect, onHover }: SuggestionPopupProps) {
  return (
    <div
      style={style}
      onMouseDown={(e) => e.preventDefault()}
      className="fixed z-50 max-h-72 w-72 overflow-y-auto rounded-lg border border-outline-variant bg-popover p-1 shadow-lg"
    >
      {items.map((item, index) => (
        <button
          key={item.id}
          type="button"
          onMouseEnter={() => onHover(index)}
          onClick={() => onSelect(item)}
          className={cn(
            "flex w-full items-center gap-2.5 rounded-md px-2.5 py-1.5 text-left transition-colors",
            index === selected
              ? "bg-primary/12 text-primary"
              : "text-on-surface hover:bg-surface-container",
          )}
        >
          {item.icon ? <ConnectorIcon connector={item.icon} size={18} /> : null}
          <div className="flex min-w-0 flex-col">
            <span className="truncate text-sm font-medium">{item.label}</span>
            {item.group ? <span className="text-[11px] text-on-surface-variant">{item.group}</span> : null}
          </div>
        </button>
      ))}
    </div>
  )
}
