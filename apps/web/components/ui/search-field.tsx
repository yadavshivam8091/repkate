"use client"

import { Search, X } from "lucide-react"

import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

/**
 * A search box. Ten screens drew this by hand, all with the same three parts —
 * a `relative` wrapper, an absolutely-placed magnifier at `left-2.5 top-1/2`,
 * and an input with `pl-8` to clear it.
 *
 * They agreed on the geometry and differed on everything optional: only the
 * Library offered a way to clear the query, and each picked its own width. Both
 * are settled here — clearing appears whenever there is something to clear, and
 * width is the caller's to pass, because a toolbar search and a palette search
 * genuinely want different ones.
 *
 * Deliberately NOT a whole toolbar. The surfaces around it diverge — status
 * filters, sorts, CSV export, pagination — and one component covering all of
 * that would take more configuration than the markup it replaces.
 */
export function SearchField({
  value,
  onChange,
  placeholder,
  className,
  autoFocus,
  inputClassName,
  "aria-label": ariaLabel,
}: {
  value: string
  onChange: (value: string) => void
  placeholder?: string
  /** Width lives here — `w-72`, `flex-1`, whatever the row needs. */
  className?: string
  autoFocus?: boolean
  /** The input itself — `h-8` for a compact toolbar, `bg-card` on a tinted
   *  surface. The icon geometry stays shared either way, which is the part that
   *  had drifted (one screen used `pl-9`, the rest `pl-8`). */
  inputClassName?: string
  "aria-label"?: string
}) {
  return (
    <div className={cn("relative", className)}>
      <Search className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-on-surface-variant" />
      <Input
        value={value}
        autoFocus={autoFocus}
        aria-label={ariaLabel ?? placeholder}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        className={cn("pl-8", value && "pr-8", inputClassName)}
      />
      {value ? (
        <button
          type="button"
          onClick={() => onChange("")}
          aria-label="Clear search"
          className="absolute right-2.5 top-1/2 -translate-y-1/2 text-on-surface-variant transition-colors hover:text-on-surface"
        >
          <X className="size-3.5" />
        </button>
      ) : null}
    </div>
  )
}
