"use client"

import { useEffect, useRef, useState } from "react"
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  Clock,
  Inbox,
  Layers,
  PlugZap,
  Zap,
  type LucideIcon,
} from "lucide-react"

import type { AppTile } from "@/workflow-app/server/api"
import { cn } from "@/lib/utils"

/**
 * The four figures Overview leads with.
 *
 * Anatomy is the platform's `KpiCard`, part for part: an icon chip and label in
 * an inset panel, the metric under it in `text-metric`, and the note strip
 * OUTSIDE that panel — rendered only when there is something to say, because an
 * always-on strip left an empty band under every card.
 *
 * The one thing added here is the count-up. It is not decoration: these numbers
 * arrive server-rendered and identical on every load, so a figure that lands
 * rather than simply existing is the only cue that the page is telling you
 * something current. It runs once, on mount, and never on a re-render.
 */

const TILE_ICON: Record<string, LucideIcon> = {
  held: Layers,
  needs_you: AlertTriangle,
  ran_today: Zap,
  failed: AlertTriangle,
  not_set_up: PlugZap,
  next_run: Clock,
  arrived_today: Inbox,
}

/** Columns match the COUNT, so a healthy app showing three cards fills the row
 *  instead of leaving a fourth-column gap where "Didn't finish" would have
 *  been. Fixed classes rather than a computed string: Tailwind only emits what
 *  it can see in the source. */
const COLUMNS: Record<number, string> = {
  1: "sm:grid-cols-1",
  2: "sm:grid-cols-2",
  3: "sm:grid-cols-2 xl:grid-cols-3",
  4: "sm:grid-cols-2 xl:grid-cols-4",
}

export function AppTiles({ tiles }: { tiles: AppTile[] }) {
  if (tiles.length === 0) return null
  return (
    <section className={cn("grid gap-3", COLUMNS[tiles.length] ?? COLUMNS[4])}>
      {tiles.map((tile) => (
        <TileCard key={tile.id} tile={tile} />
      ))}
    </section>
  )
}

function TileCard({ tile }: { tile: AppTile }) {
  const Icon = TILE_ICON[tile.id] ?? (tile.tone === "positive" ? CheckCircle2 : Layers)
  return (
    <div className="card-raised flex h-full flex-col rounded-xl border border-outline-variant bg-card p-2.5">
      <div className="flex flex-col gap-3 rounded-lg bg-surface-container px-3.5 py-3">
        <div className="flex items-center gap-2">
          <span className="flex size-6 shrink-0 items-center justify-center rounded-md border border-primary/20 bg-primary/10">
            <Icon className="size-3.5 text-primary" />
          </span>
          <span className="ui-label truncate">{tile.label}</span>
        </div>
        <span
          className={cn(
            "text-metric text-on-surface tabular-nums",
            tile.tone === "urgent" && "text-error",
            tile.tone === "positive" && "text-success",
          )}
        >
          <CountUp value={tile.value} to={tile.count} />
        </span>
      </div>

      {tile.note ? (
        <div className="flex min-h-7 items-center px-2 pt-2">
          <span
            className={cn(
              "inline-flex items-center gap-1 text-xs font-medium",
              tile.tone === "urgent"
                ? "text-error"
                : tile.tone === "positive"
                  ? "text-success"
                  : "text-on-surface-variant",
            )}
          >
            <NoteIcon note={tile.note} />
            {tile.note}
          </span>
        </div>
      ) : null}
    </div>
  )
}

/** An arrow only on a real movement. The platform's own rule: "All good ↗"
 *  implies a movement that did not happen. */
function NoteIcon({ note }: { note: string }) {
  if (note.includes("more than")) return <ArrowUpRight className="size-3.5" />
  if (note.includes("fewer than")) return <ArrowDownRight className="size-3.5" />
  return null
}

/** Counts from zero to `to` on mount, then renders `value` verbatim forever.
 *
 *  `value` is the authority, not the number: the server formats it (Indian
 *  grouping, an em dash for absent) and this must never reformat it. So the
 *  animation runs on the integer and the final frame is the string the server
 *  sent — which also means a tile with no integer behind it (a currency total)
 *  simply appears, rather than counting through wrongly-grouped intermediates.
 */
function CountUp({ value, to }: { value: string; to: number | null }) {
  // Starts as null — meaning "not animating", so the server-rendered HTML and
  // everything before hydration shows the REAL figure. Starting at 0 rendered
  // a row of four zeroes into the HTML, which is the exact "reads as a broken
  // dashboard" failure the tiles exist to avoid, and it stayed that way for
  // anyone whose JS never arrived.
  const [shown, setShown] = useState<number | null>(null)
  const done = useRef(false)

  useEffect(() => {
    if (to === null || to === 0 || done.current) return
    done.current = true
    // A person who asked for less motion gets the number, not a performance.
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      setShown(to)
      return
    }
    // Short, and ease-out: the figure should arrive, not scroll past.
    const DURATION = 550
    let frame = 0
    const start = performance.now()
    const step = (now: number) => {
      const progress = Math.min((now - start) / DURATION, 1)
      const eased = 1 - (1 - progress) ** 3
      setShown(Math.round(to * eased))
      if (progress < 1) frame = requestAnimationFrame(step)
    }
    frame = requestAnimationFrame(step)
    return () => cancelAnimationFrame(frame)
  }, [to])

  if (shown === null || to === null || shown >= to) return <>{value}</>
  return <>{shown}</>
}
