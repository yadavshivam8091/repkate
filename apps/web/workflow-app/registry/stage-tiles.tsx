
/**
 * "12 at Interview" — the stage distribution. Lens-named, SQL-counted
 * (`GROUP BY last_completed_step_id`, mapped through the section's stage
 * rules server-side); this component only lays out what it is given.
 *
 * A plain row of chips, not `StatTiles`' cards: this is a distribution
 * (every entry shares a scale), not a set of independent headline numbers.
 */
export function StageTiles({ tiles }: { tiles: { label: string; count: number | null }[] }) {
  if (tiles.length === 0) return null

  return (
    <div className="flex flex-wrap gap-2">
      {tiles.map((tile) => (
        <span
          key={tile.label}
          className="inline-flex items-center gap-1.5 rounded-full border border-outline-variant bg-surface-container-lowest px-3 py-1 text-xs"
        >
          <span className="font-semibold tabular-nums text-primary">{tile.count ?? "—"}</span>
          <span className="text-muted-foreground">{tile.label}</span>
        </span>
      ))}
    </div>
  )
}
