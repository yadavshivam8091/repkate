"use client"

import { useCallback, useEffect, useState } from "react"
import { LayoutGrid, List } from "lucide-react"

import { cn } from "@/lib/utils"

/**
 * Table ⇄ cards, for a page that lists things.
 *
 * NOT a mode. A mode changes what the tool does; this changes how one list is
 * drawn, which is why every list product has it and none of them name it.
 * Search, filters, sorting and pagination all sit OUTSIDE the switch and keep
 * working untouched — only the rows region swaps.
 */
export type ViewMode = "table" | "cards"

const PREFIX = "repkate:view:"

/** Below this, a seven-column table is a sideways scroll nobody performs. */
const PHONE = "(max-width: 640px)"

/**
 * The remembered choice for one list, per viewer.
 *
 * First paint is ALWAYS `table`, deliberately: the server can know neither the
 * stored preference nor the viewport, so reading either during render is the
 * hydration mismatch that already bit the dashboard's dates once. The stored
 * value arrives in an effect instead — one frame of table, then the real view.
 */
export function useViewMode(key: string): [ViewMode, (mode: ViewMode) => void] {
  const [mode, setMode] = useState<ViewMode>("table")

  useEffect(() => {
    let stored: string | null = null
    try {
      stored = window.localStorage.getItem(PREFIX + key)
    } catch {
      // A private window or blocked site data throws on ACCESS, not just on
      // write. Falling through leaves the default, which is a working page.
    }
    if (stored === "table" || stored === "cards") {
      setMode(stored)
      return
    }
    // No choice made yet — the screen decides. An explicit choice always wins
    // over this, including a phone user who asked for the table.
    if (window.matchMedia(PHONE).matches) setMode("cards")
  }, [key])

  const choose = useCallback(
    (next: ViewMode) => {
      setMode(next)
      try {
        window.localStorage.setItem(PREFIX + key, next)
      } catch {
        // The view still changed; only its persistence is lost.
      }
    },
    [key],
  )

  return [mode, choose]
}

export function ViewToggle({
  mode,
  onChange,
  className,
}: {
  mode: ViewMode
  onChange: (mode: ViewMode) => void
  className?: string
}) {
  return (
    <div
      role="group"
      aria-label="How this list is shown"
      className={cn(
        "inline-flex h-8 shrink-0 items-center gap-0.5 rounded-lg border border-outline-variant bg-card p-0.5",
        className,
      )}
    >
      <Option
        icon={List}
        label="Table view"
        active={mode === "table"}
        onClick={() => onChange("table")}
      />
      <Option
        icon={LayoutGrid}
        label="Card view"
        active={mode === "cards"}
        onClick={() => onChange("cards")}
      />
    </div>
  )
}

function Option({
  icon: Icon,
  label,
  active,
  onClick,
}: {
  icon: typeof List
  label: string
  active: boolean
  onClick: () => void
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      // `aria-pressed` rather than a label that changes: the control is the
      // same control whichever view is on, and a screen reader should hear
      // which one is selected, not a different button name.
      aria-pressed={active}
      title={label}
      className={cn(
        "flex size-7 items-center justify-center rounded-md transition-colors",
        active
          ? "bg-surface-container-high text-on-surface"
          : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface",
      )}
    >
      <Icon className="size-4" />
      <span className="sr-only">{label}</span>
    </button>
  )
}
