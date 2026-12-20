import { Card, CardContent } from "@/components/ui/card"
import { CountUp } from "@/components/ui/count-up"
import { TONE_TEXT } from "@/lib/tone"
import { cn } from "@/lib/utils"

export type Aggregate =
  | "count(rows)"
  | "count(rows[ok])"
  | "count(rows[attention])"
  | "count(rows[pending])"

type Counts = { total: number; attention: number; ok: number | null; pending: number | null }

function tileValue(
  aggregate: Aggregate,
  counts: Counts
): number | null {
  switch (aggregate) {
    case "count(rows)":
      return counts.total
    case "count(rows[attention])":
      return counts.attention
    case "count(rows[ok])":
      return counts.ok
    case "count(rows[pending])":
      return counts.pending
    default:
      return null
  }
}

/** Semantic tone, not colour — the design system decides what "warn" looks like. */
const TONE_CLASS: Record<"plain" | "warn" | "good", string> = {
  plain: "",
  warn: TONE_TEXT.warning,
  good: TONE_TEXT.success,
}

export function StatTiles({
  tiles,
  counts,
}: {
  tiles: { label: string; value: Aggregate; tone: "plain" | "warn" | "good" }[]
  counts: Counts
}) {
  if (tiles.length === 0) return null

  return (
    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
      {tiles.map((tile, i) => (
        <StatTile key={tile.label} label={tile.label} value={tileValue(tile.value, counts)} tone={tile.tone} index={i} />
      ))}
    </div>
  )
}

/** One headline figure. Null draws "—", never a guessed zero. */
export function StatTile({
  label,
  value,
  tone,
  index = 0,
}: {
  label: string
  value: number | null
  tone: "plain" | "warn" | "good"
  index?: number
}) {
  return (
    <Card className="dash-rise" style={{ animationDelay: `${index * 60}ms` }}>
      <CardContent className="flex flex-col gap-1">
        {/* A figure a person acts on gets size and tabular numerals.
            `text-metric` is the platform's own token for exactly this, so
            a section's tiles and the app's cards read at one size. It was
            `font-serif`, which resolved to Plex Serif only while the app
            surface had its own fonts. */}
        <span className={cn("text-kpi text-on-surface tabular-nums", TONE_CLASS[tone])}>
          {value === null ? "—" : <CountUp value={String(value)} />}
        </span>
        <span className="flex items-center gap-1.5 text-xs uppercase tracking-wider text-muted-foreground">
          {tone === "plain" ? <span aria-hidden className="size-1.5 rounded-full bg-primary" /> : null}
          {label}
        </span>
      </CardContent>
    </Card>
  )
}
