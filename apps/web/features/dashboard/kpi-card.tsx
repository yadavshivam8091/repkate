"use client"

import Link from "next/link"

import { useTranslations } from "next-intl"
import { ArrowDownRight, ArrowUpRight } from "lucide-react"

import type { DashboardStat } from "@/lib/api/dashboard"
import { cn } from "@/lib/utils"
import { CountUp } from "@/components/ui/count-up"
import { STAT_ICON } from "./stat-meta"

/**
 * The reference dashboard's KPI card, measured from the source image rather
 * than eyeballed:
 *
 *   card      #fdfdfd  ← WHITE, and it is a FRAME, not a fill
 *     panel   #f5f5f5  ← grey inset, ~10px in from the card edge
 *       chip  #ffffff  ← the brightest step, holding the icon
 *     footer  #fdfdfd  ← trend sits on the white, outside the panel
 *
 * The counter-intuitive part: the page is ALSO #f5f5f5, so the grey panel
 * matches the page and the white is only the border around it. The card reads
 * as recessed rather than raised, which is why a plain white filled card
 * looked wrong against this reference.
 */
export function KpiCard({
  stat,
  /** Overrides the dashboard's own label — the runs feed reuses this card for
   *  the same stat ids under its own names ("Total Runs", not "Runs Today"). */
  label,
  /** Applied to the card ROOT (the Link, or the div when there is no href), so a
   *  caller can stagger the entrance without a wrapper that would break the
   *  equal-height grid. */
  className,
  style,
}: {
  stat: DashboardStat
  label?: string
  className?: string
  style?: React.CSSProperties
}) {
  const t = useTranslations("dashboard")
  const Icon = STAT_ICON[stat.id]
  // A trend is a delta, so its direction carries the meaning, not its sign
  // character: "-2%" on AI spend would be good news. Colour follows the arrow.
  const falling = stat.trend?.trim().startsWith("-")
  const TrendIcon = falling ? ArrowDownRight : ArrowUpRight

  // `stat.href` was carried by the API and never used — the Failed card points
  // at /runs?status=failed. A KPI that names a problem should take you to it.
  const body = (
    <div
      className={cn(
        "card-raised flex h-full flex-col rounded-xl bg-card p-2.5 border border-outline-variant",
        !stat.href && className,
      )}
      style={stat.href ? undefined : style}
    >
      <div className="flex flex-col gap-3 rounded-lg bg-surface-container px-3.5 py-3">
        <div className="flex items-center gap-2">
          <span className="flex size-6 shrink-0 items-center justify-center rounded-md bg-surface-bright border border-outline-variant">
            <Icon className="size-3.5 text-on-surface-variant" />
          </span>
          <span className="ui-label truncate">
            {label ?? t(`stats.${stat.id}`)}
          </span>
        </div>
        <span
          className={cn(
            "text-kpi text-on-surface tabular-nums",
            stat.urgent && "text-error",
          )}
        >
          <CountUp value={stat.value} />
        </span>
      </div>

      {/* Rendered only when there is something to say — an always-on strip
          left an empty band under every card on screens that carry no trend
          (the runs feed). Cards in a row still line up: the grid stretches
          them and this sits at the bottom of the flex column. */}
      {stat.trend || stat.urgent ? (
        <div className="flex min-h-7 items-center px-2 pt-2">
          {stat.trend ? (
            <span
              className={cn(
                "inline-flex items-center gap-1 text-xs font-medium",
                // A NOTE takes its colour from trendTone; a DELTA takes it from
                // the arrow's direction.
                stat.trendTone === "warning"
                  ? "text-amber-600 dark:text-amber-500"
                  : stat.trendTone === "neutral"
                    ? "text-on-surface-variant"
                    : stat.trendTone === "positive"
                      ? "text-emerald-600 dark:text-emerald-400"
                      : falling
                        ? "text-error"
                        : "text-success",
              )}
            >
              {/* No arrow on a note — "All good ↗" implies a movement that did
                  not happen. */}
              {stat.trendTone ? null : <TrendIcon className="size-3.5" />}
              {stat.trend}
            </span>
          ) : (
            <span className="text-xs font-medium text-error">{t("stats.urgent")}</span>
          )}
        </div>
      ) : null}
    </div>
  )

  if (!stat.href) return body
  return (
    <Link
      href={stat.href}
      className={cn(
        "card-raised-hover block rounded-xl focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-primary",
        className,
      )}
      style={style}
    >
      {body}
    </Link>
  )
}
