"use client"

/**
 * Generic label/value renderers — the audit found six local copies of these.
 *
 *   <MetaItem label="Status" value="Completed" />        stacked, for meta grids
 *   <KeyValueRows data={run.summary_json} />             dt/dd rows for JSON objects
 */

import { cn } from "@/lib/utils"

export function MetaItem({
  label,
  value,
  tabular = true,
}: {
  label: string
  value: string
  tabular?: boolean
}) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-xs font-medium tracking-wide text-muted-foreground uppercase">
        {label}
      </span>
      <span className={cn("text-sm font-medium text-on-surface", tabular && "tabular-nums")}>
        {value}
      </span>
    </div>
  )
}

/** Flat JSON object as label/value rows; nested values are pretty-printed. */
export function KeyValueRows({ data }: { data: Record<string, unknown> }) {
  const entries = Object.entries(data)
  if (entries.length === 0) {
    return <p className="text-sm text-muted-foreground">No data.</p>
  }
  return (
    <dl className="flex flex-col gap-2.5">
      {entries.map(([key, value]) => (
        <div key={key} className="flex flex-col gap-0.5 sm:flex-row sm:gap-4">
          <dt className="w-48 shrink-0 text-xs font-medium tracking-wide text-muted-foreground uppercase">
            {key}
          </dt>
          <dd className="min-w-0 flex-1 text-sm break-words text-on-surface">
            {typeof value === "object" ? (
              <pre className="overflow-x-auto rounded-md bg-surface-container-low p-2 text-xs">
                {JSON.stringify(value, null, 2)}
              </pre>
            ) : (
              String(value)
            )}
          </dd>
        </div>
      ))}
    </dl>
  )
}
