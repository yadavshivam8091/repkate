import { Card, CardContent, CardHeader } from "@/components/ui/card"

import type { TrendPoint } from "@/workflow-app/server/api"

/**
 * What this app did, per day, for a fortnight.
 *
 * An area chart drawn as one SVG path rather than a chart library: the shape is
 * a fixed 14-point series with no axes, no legend, no tooltip and no
 * interaction, so a library would ship 40kB to draw two polylines. Failures are
 * a second, filled series in the error tone — the whole point of the chart is
 * that a run of failures is visible as a shape before anybody reads a number.
 *
 * Server-rendered, deliberately: it is the same on every load, so nothing here
 * needs to be a client component.
 */
export function TrendCard({
  points,
  title,
  unit = "run",
}: {
  points: TrendPoint[]
  /** Replaces "Last N days" — a series source names what it counts. */
  title?: string
  /** The counted thing's word, singular. */
  unit?: string
}) {
  const total = points.reduce((sum, point) => sum + point.runs, 0)
  if (points.length < 2) return null

  const peak = Math.max(...points.map((point) => point.runs), 1)
  const W = 300
  const H = 64

  const x = (index: number) => (index / (points.length - 1)) * W
  const y = (runs: number) => H - (runs / peak) * (H - 6)

  const line = (pick: (point: TrendPoint) => number) =>
    points.map((point, index) => `${x(index)},${y(pick(point))}`).join(" ")

  const runs = line((point) => point.runs)
  const failed = line((point) => point.failed)
  const failures = points.reduce((sum, point) => sum + point.failed, 0)


  return (
    <Card className="dash-rise border-outline-variant pt-0 transition-shadow duration-150">
      <CardHeader className="flex flex-row items-center justify-between gap-2 border-b border-outline-variant/70 bg-surface-container/50 pt-(--card-spacing)">
        <span className="ui-panel-title">{title ?? `Last ${points.length} days`}</span>
        <span className="text-xs text-on-surface-variant tabular-nums">
          {total === 0
            ? title ? "Nothing yet" : "Nothing ran"
            : `${total} ${total === 1 ? unit : `${unit}s`}${
                failures > 0 ? ` · ${failures} didn't finish` : ""
              }`}
        </span>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <svg
          viewBox={`0 0 ${W} ${H}`}
          preserveAspectRatio="none"
          className="h-16 w-full overflow-visible"
          role="img"
          aria-label={`${total} runs over the last ${points.length} days`}
        >
          {/* A quiet fortnight draws a flat line along the floor rather than
              hiding the chart: a page whose shape changes when nothing happened
              makes a person wonder what broke. */}
          <polygon
            points={`0,${H} ${runs} ${W},${H}`}
            className={total === 0 ? "fill-transparent" : "trend-area fill-primary/10"}
          />
          <polyline
            points={runs}
            pathLength={1}
            className={
              total === 0
                ? "trend-line fill-none stroke-outline-variant"
                : "trend-line fill-none stroke-primary"
            }
            strokeWidth="1.5"
            vectorEffect="non-scaling-stroke"
          />
          {failures > 0 ? (
            <polyline
              points={failed}
              pathLength={1}
              className="trend-line fill-none stroke-error"
              strokeWidth="1.5"
              vectorEffect="non-scaling-stroke"
            />
          ) : null}
          {/* The endpoint, emphasised — today is the point a person is looking
              for, and a line without it ends ambiguously. */}
          <circle
            cx={W}
            cy={y(points[points.length - 1].runs)}
            r="2.5"
            className={total === 0 ? "trend-dot fill-outline-variant" : "trend-dot fill-primary"}
            vectorEffect="non-scaling-stroke"
          />
        </svg>

        <div className="flex justify-between text-[11px] text-on-surface-variant tabular-nums">
          <span>{dayLabel(points[0].day)}</span>
          <span>{title ? dayLabel(points[points.length - 1].day) : "Today"}</span>
        </div>
      </CardContent>
    </Card>
  )
}

function dayLabel(iso: string): string {
  const at = new Date(iso)
  if (!Number.isFinite(at.getTime())) return ""
  return at.toLocaleDateString(undefined, { day: "numeric", month: "short" })
}
