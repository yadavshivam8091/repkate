"use client"

/**
 * A field that shows variable NAMES and stores variable PATHS.
 *
 * Every builder we looked at (Activepieces, Pipedream, Zapier, n8n, Make) binds
 * variable insertion to the field and never shows the wire token — you type or
 * click a name, and a `{{$.steps.…}}` reference goes in underneath.
 *
 * This is a NATIVE textarea/input, not a contenteditable. A contenteditable can
 * render a reference as a real pill, but it is also a well of caret and
 * re-render bugs — and one of them stopped typing from landing at all. Typing is
 * the whole job of this field, so it wins: the control is native, and a
 * reference shows as a readable mention token `@{Invoice number}` in the text
 * rather than a styled chip. The raw path is still never shown, and the value
 * the document stores is unchanged.
 *
 * Two ways in, one source:
 *   • type `@` → inline suggestions, filtered by name
 *   • click ⧉  → the same list, to browse
 * Both insert a mention at the cursor. On blur (and on insert) the mentions are
 * turned back into paths for the document.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { Braces } from "lucide-react"

import { cn } from "@/lib/utils"

export type Variable = {
  /** The stored value — `{{$.steps.id.output.field}}`. */
  ref: string
  /** What the user sees — "Invoice number". */
  label: string
  /** Which step it came from, for grouping. */
  step: string
  /** A real value from the last run, when one exists. */
  sample?: string | null
}

const REF_RE = /\{\{\s*\$\.[^}]+\}\}/g
/** A mention in the display text: `@{Invoice number}`. Braces delimit the label
 *  so a multi-word name parses back unambiguously and a stray `@` the user types
 *  never swallows the following words. */
const MENTION_RE = /@\{([^}]+)\}/g

/** Compare references ignoring inner whitespace — a stored `{{ $.x }}` and a
 *  generated `{{$.x}}` are the same reference. */
function normalizeRef(ref: string): string {
  return ref.replace(/\s+/g, "")
}

/** Split a stored value into plain-text and reference segments, in order. */
function segments(value: string): Array<{ text: string } | { ref: string }> {
  const out: Array<{ text: string } | { ref: string }> = []
  let last = 0
  for (const m of value.matchAll(REF_RE)) {
    if (m.index! > last) out.push({ text: value.slice(last, m.index) })
    out.push({ ref: m[0] })
    last = m.index! + m[0].length
  }
  if (last < value.length) out.push({ text: value.slice(last) })
  return out
}

const GENERIC = /^(result|output|data|response|value|body|payload)$/i

/** A friendly label for a ref we have no exact entry for. A NAMED leaf becomes
 *  words ("legal_name" → "Legal name"); a GENERIC leaf ("result") carries no
 *  meaning, so it takes the STEP's name via the id in the ref. Either way the
 *  raw token never reaches the screen. */
function fallbackLabel(ref: string, stepNames: Map<string, string>): string {
  const inner = ref.replace(/[{}]/g, "").trim()
  const parts = inner.split(".")
  const leaf = parts.pop() ?? inner
  const stepId = parts[0] === "$" && parts[1] === "steps" ? parts[2] : undefined
  if (GENERIC.test(leaf) && stepId && stepNames.has(stepId)) {
    return stepNames.get(stepId)!
  }
  const words = leaf.replace(/[-_]+/g, " ").trim()
  return words ? words[0].toUpperCase() + words.slice(1) : leaf
}

export function VariableInput({
  value,
  variables,
  stepNames,
  multiline = false,
  placeholder,
  disabled,
  onCommit,
}: {
  value: string
  variables: Variable[]
  /** step id → step name, for labelling references whose field isn't in the
   *  declared-output list (a `.result` the connector produces but never named). */
  stepNames: Map<string, string>
  multiline?: boolean
  placeholder?: string
  disabled?: boolean
  onCommit: (next: string) => void
}) {
  const field = useRef<HTMLTextAreaElement & HTMLInputElement>(null)
  const focused = useRef(false)
  const [query, setQuery] = useState<string | null>(null)
  const [active, setActive] = useState(0)

  const labelFor = useCallback(
    (ref: string) =>
      variables.find((v) => normalizeRef(v.ref) === normalizeRef(ref))?.label ??
      fallbackLabel(ref, stepNames),
    [variables, stepNames],
  )

  /** label → ref, for turning a mention back into a path. */
  const refByLabel = useMemo(() => {
    const map = new Map<string, string>()
    for (const v of variables) if (!map.has(v.label)) map.set(v.label, v.ref)
    return map
  }, [variables])

  /** Stored paths → display text with `@{Label}` mentions. */
  const toDisplay = useCallback(
    (stored: string) =>
      segments(stored)
        .map((seg) => ("ref" in seg ? `@{${labelFor(seg.ref)}}` : seg.text))
        .join(""),
    [labelFor],
  )

  /** Display text → stored paths. A mention whose label we don't know is left as
   *  typed — it is just text the user wrote, not a reference. */
  const toStored = useCallback(
    (display: string) =>
      display.replace(MENTION_RE, (whole, label) => refByLabel.get(label) ?? whole),
    [refByLabel],
  )

  const [text, setText] = useState(() => toDisplay(value))

  /** Re-sync from the document ONLY while unfocused — the field owns its content
   *  while you type. `labelsKey` re-runs this once the earlier steps' catalogue
   *  loads and a mention's label resolves from an id to a real name. */
  const labelsKey = variables.map((v) => `${v.ref}=${v.label}`).join("|")
  useEffect(() => {
    if (focused.current) return
    setText(toDisplay(value))
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value, labelsKey])

  /** The `@query` (or `@{query`) immediately before the caret, or null. */
  const queryBefore = (upToCaret: string): string | null => {
    const m = upToCaret.match(/@\{?([\w ]*)$/)
    return m ? m[1] : null
  }

  const matches = useMemo(() => {
    const q = (query ?? "").toLowerCase().trim()
    if (q === "") return variables
    return variables.filter((v) =>
      `${v.label} ${v.sample ?? ""}`.toLowerCase().includes(q),
    )
  }, [query, variables])

  const insert = (v: Variable) => {
    const el = field.current
    const caret = el?.selectionStart ?? text.length
    const before = text.slice(0, caret)
    const after = text.slice(caret)
    // Replace the `@query` the user was typing, if any, with the mention.
    const at = before.search(/@\{?[\w ]*$/)
    const start = at >= 0 ? at : caret
    const token = `@{${v.label}} `
    const next = before.slice(0, start) + token + after
    setText(next)
    onCommit(toStored(next))
    setQuery(null)
    setActive(0)
    const pos = start + token.length
    // Restore focus + caret after the mention on the next frame.
    requestAnimationFrame(() => {
      el?.focus()
      el?.setSelectionRange(pos, pos)
    })
  }

  const onType = (
    event: React.ChangeEvent<HTMLTextAreaElement | HTMLInputElement>,
  ) => {
    const next = event.target.value
    setText(next)
    setQuery(queryBefore(next.slice(0, event.target.selectionStart ?? next.length)))
  }

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (query !== null && matches.length > 0) {
      if (event.key === "ArrowDown") {
        event.preventDefault()
        setActive((i) => (i + 1) % matches.length)
        return
      }
      if (event.key === "ArrowUp") {
        event.preventDefault()
        setActive((i) => (i - 1 + matches.length) % matches.length)
        return
      }
      if (event.key === "Enter") {
        event.preventDefault()
        insert(matches[active])
        return
      }
      if (event.key === "Escape") {
        setQuery(null)
        return
      }
    }
    if (!multiline && event.key === "Enter") event.preventDefault()
  }

  const commonClassName = cn(
    "min-h-8 w-full rounded-lg border border-outline-variant bg-card px-2 py-1.5",
    "text-[11px] leading-relaxed text-on-surface outline-none",
    "placeholder:text-on-surface-variant",
    "focus:border-primary focus:ring-2 focus:ring-primary/20",
    disabled && "pointer-events-none opacity-60",
  )

  return (
    <div className="relative flex-1">
      <div className="flex items-start gap-1">
        {multiline ? (
          <textarea
            ref={field}
            value={text}
            disabled={disabled}
            placeholder={placeholder}
            rows={4}
            onFocus={() => {
              focused.current = true
            }}
            onChange={onType}
            onKeyDown={onKeyDown}
            onBlur={() => {
              focused.current = false
              setTimeout(() => setQuery(null), 120)
              onCommit(toStored(text))
            }}
            className={cn(commonClassName, "resize-y")}
          />
        ) : (
          <input
            ref={field}
            type="text"
            value={text}
            disabled={disabled}
            placeholder={placeholder}
            onFocus={() => {
              focused.current = true
            }}
            onChange={onType}
            onKeyDown={onKeyDown}
            onBlur={() => {
              focused.current = false
              setTimeout(() => setQuery(null), 120)
              onCommit(toStored(text))
            }}
            className={commonClassName}
          />
        )}
        <button
          type="button"
          disabled={disabled}
          onMouseDown={(e) => e.preventDefault()} // keep the field focused
          onClick={() => {
            field.current?.focus()
            setQuery(query === null ? "" : null)
          }}
          title="Insert data from an earlier step"
          className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-outline-variant text-on-surface-variant transition-colors hover:border-primary hover:text-primary"
        >
          <Braces className="size-3.5" />
        </button>
      </div>

      {query !== null ? (
        <Suggestions
          matches={matches}
          active={active}
          onPick={insert}
          onHover={setActive}
          hasVariables={variables.length > 0}
        />
      ) : null}
    </div>
  )
}

function Suggestions({
  matches,
  active,
  onPick,
  onHover,
  hasVariables,
}: {
  matches: Variable[]
  active: number
  onPick: (v: Variable) => void
  onHover: (i: number) => void
  hasVariables: boolean
}) {
  if (!hasVariables) {
    return (
      <div className="absolute z-50 mt-1 w-full rounded-lg border border-outline-variant bg-card p-2 text-[11px] text-on-surface-variant shadow-lg">
        No earlier steps to read from yet.
      </div>
    )
  }
  if (matches.length === 0) {
    return (
      <div className="absolute z-50 mt-1 w-full rounded-lg border border-outline-variant bg-card p-2 text-[11px] text-on-surface-variant shadow-lg">
        No match.
      </div>
    )
  }
  return (
    <div className="absolute z-50 mt-1 max-h-56 w-full overflow-y-auto rounded-lg border border-outline-variant bg-card py-1 shadow-lg">
      {matches.map((v, i) => (
        <button
          key={v.ref}
          type="button"
          onMouseDown={(e) => e.preventDefault()}
          onMouseEnter={() => onHover(i)}
          onClick={() => onPick(v)}
          className={cn(
            "flex w-full items-baseline gap-2 px-2.5 py-1.5 text-left",
            i === active ? "bg-surface-container" : "hover:bg-surface-container-low",
          )}
        >
          <span className="shrink-0 text-[11px] font-medium text-on-surface">{v.label}</span>
          {v.sample ? (
            <span className="truncate text-[10px] text-on-surface-variant">{v.sample}</span>
          ) : null}
          <span className="ml-auto shrink-0 text-[10px] text-on-surface-variant">{v.step}</span>
        </button>
      ))}
    </div>
  )
}
