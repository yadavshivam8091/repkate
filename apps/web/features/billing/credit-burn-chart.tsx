"use client"

/**
 * Daily credit burn — a stacked column per day, split by what consumed the
 * credits.
 *
 * Form: magnitude over time with a part-to-whole split, so columns. Not a line
 * (the days are discrete buckets, not a continuous signal) and not a pie (there
 * is a time axis).
 *
 * Colour: five categorical slots from `--credit-*`, assigned in FIXED order so a
 * category keeps its hue however many appear. Those tokens are a separate ramp
 * from `--chart-*` because the app's chart-1 fails the chroma floor (0.086 —
 * it reads gray in a stacked segment) and chart-3 falls under 3:1 on the card.
 * Both light and dark steps were validated: lightness band, chroma floor, CVD
 * separation, normal-vision floor, contrast.
 *
 * The worst adjacent pair sits in the 6–8 tritan floor band, which is legal only
 * with secondary encoding — hence the always-present legend, the 2px surface gap
 * between segments, and the tooltip naming each category. The usage table below
 * the chart is the table view.
 */

import { useState } from "react"

import { CHART_CATEGORIES, toChartCategory, type DailySpend } from "@/lib/api/billing"
import { cn } from "@/lib/utils"

const CHART_HEIGHT = 168
const MIN_BAR = 2

export function CreditBurnChart({ daily }: { daily: DailySpend[] }) {
  const [hovered, setHovered] = useState<number | null>(null)

  const columns = daily.map((row) => {
    const totals = new Map<string, number>()
    for (const [category, credits] of Object.entries(row.by_category)) {
      const key = toChartCategory(category as never)
      totals.set(key, (totals.get(key) ?? 0) + Number(credits ?? 0))
    }
    return { day: row.day, total: Number(row.total), byCategory: totals }
  })

  const peak = Math.max(...columns.map((column) => column.total), 1)
  // A tick every ~quarter of the peak, rounded to something a person reads.
  const ticks = niceTicks(peak)
  const scale = (value: number) => (value / ticks[ticks.length - 1]) * CHART_HEIGHT

  if (columns.length === 0) {
    return (
      <p className="py-10 text-center text-sm text-on-surface-variant">
        No credits spent in this window.
      </p>
    )
  }

  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-3">
        {/* Y axis — recessive, and labelled in credits so the unit is never a guess. */}
        <div
          className="relative w-10 shrink-0 text-[10px] tabular-nums text-on-surface-variant"
          style={{ height: CHART_HEIGHT }}
        >
          {ticks.map((tick) => (
            <span
              key={tick}
              className="absolute right-0 -translate-y-1/2"
              style={{ bottom: scale(tick) }}
            >
              {formatCredits(tick)}
            </span>
          ))}
        </div>

        <div className="relative min-w-0 flex-1">
          {/* Grid: hairlines behind the marks, never competing with them. */}
          <div className="absolute inset-0" style={{ height: CHART_HEIGHT }}>
            {ticks.map((tick) => (
              <span
                key={tick}
                className="absolute left-0 right-0 border-t border-outline-variant/40"
                style={{ bottom: scale(tick) }}
              />
            ))}
          </div>

          <div
            className="relative flex items-end gap-[3px]"
            style={{ height: CHART_HEIGHT }}
            onMouseLeave={() => setHovered(null)}
          >
            {columns.map((column, index) => (
              <div
                key={column.day}
                onMouseEnter={() => setHovered(index)}
                className="group relative flex h-full min-w-0 flex-1 cursor-default flex-col justify-end"
              >
                {/* Hit target is the whole column, not the bar — a 4px-tall
                    segment is not something anyone can point at. */}
                <span className="absolute inset-0" aria-hidden />
                <div className="flex flex-col-reverse gap-[2px]">
                  {CHART_CATEGORIES.map((category) => {
                    const value = column.byCategory.get(category.key) ?? 0
                    if (value <= 0) return null
                    return (
                      <span
                        key={category.key}
                        className={cn(
                          "w-full rounded-[2px] transition-opacity",
                          hovered !== null && hovered !== index && "opacity-40",
                        )}
                        style={{
                          height: Math.max(scale(value), MIN_BAR),
                          background: category.token,
                        }}
                      />
                    )
                  })}
                </div>
              </div>
            ))}
          </div>

          <div className="mt-1.5 flex gap-[3px]">
            {columns.map((column, index) => (
              <span
                key={column.day}
                className={cn(
                  "min-w-0 flex-1 truncate text-center text-[10px] tabular-nums",
                  hovered === index ? "text-on-surface" : "text-on-surface-variant",
                )}
              >
                {/* Only every few labels, or 30 days of dates collide. */}
                {index % Math.ceil(columns.length / 8) === 0 ? dayLabel(column.day) : ""}
              </span>
            ))}
          </div>

          {hovered !== null ? <Tooltip column={columns[hovered]} /> : null}
        </div>
      </div>

      {/* Legend is always present: identity must never be colour alone. */}
      <div className="flex flex-wrap gap-x-4 gap-y-1.5 pl-13">
        {CHART_CATEGORIES.map((category) => (
          <span key={category.key} className="flex items-center gap-1.5 text-xs">
            <span
              className="size-2 shrink-0 rounded-[2px]"
              style={{ background: category.token }}
              aria-hidden
            />
            <span className="text-on-surface-variant">{category.label}</span>
          </span>
        ))}
      </div>
    </div>
  )
}

function Tooltip({
  column,
}: {
  column: { day: string; total: number; byCategory: Map<string, number> }
}) {
  return (
    <div className="pointer-events-none absolute -top-2 left-1/2 z-10 w-48 -translate-x-1/2 rounded-lg border border-outline-variant bg-card p-2.5 shadow-md">
      <p className="text-xs font-medium text-on-surface">
        {dayLabel(column.day, true)} · {formatCredits(column.total)} credits
      </p>
      <div className="mt-1.5 flex flex-col gap-1">
        {CHART_CATEGORIES.map((category) => {
          const value = column.byCategory.get(category.key) ?? 0
          if (value <= 0) return null
          return (
            <span key={category.key} className="flex items-center gap-1.5 text-xs">
              <span
                className="size-2 shrink-0 rounded-[2px]"
                style={{ background: category.token }}
                aria-hidden
              />
              <span className="flex-1 text-on-surface-variant">{category.label}</span>
              <span className="tabular-nums text-on-surface">{formatCredits(value)}</span>
            </span>
          )
        })}
      </div>
    </div>
  )
}

/** Axis ticks a person reads: 0, then three steps to a rounded peak. */
function niceTicks(peak: number): number[] {
  const magnitude = 10 ** Math.floor(Math.log10(peak))
  const step = Math.ceil(peak / 4 / magnitude) * magnitude
  return [0, step, step * 2, step * 3, step * 4]
}

function formatCredits(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1)
}

function dayLabel(day: string, long = false): string {
  const date = new Date(day)
  if (Number.isNaN(date.getTime())) return day
  return date.toLocaleDateString(undefined, {
    day: "numeric",
    month: long ? "long" : "short",
  })
}
