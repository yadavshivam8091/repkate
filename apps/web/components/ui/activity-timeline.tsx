"use client"

/**
 * The day-grouped activity timeline — one row per thing that happened, under a
 * day bar. Used by the workflow activity page; the runs feed has its own
 * card-on-a-rail timeline (features/runs/list/run-timeline.tsx).
 *
 * Callers map their own domain objects to `TimelineEntry` and hand over a
 * flat, newest-first list; grouping by calendar day happens here.
 */

import Link from "next/link"
import { ArrowRight, type LucideIcon } from "lucide-react"

import { cn } from "@/lib/utils"

export type TimelineEntry = {
  id: string
  /** ISO timestamp — drives both the time column and the day grouping. */
  at: string
  icon: LucideIcon
  /** Text-colour class for the icon, e.g. "text-emerald-600". */
  tone: string
  title: string
  /** Secondary line — duration, failure reason, commit message. */
  detail: string | null
  /** Right-aligned trailing note — who did it, or a duration. */
  meta: string | null
  href: string | null
}

/** "Today" / "Yesterday" / a date — the axis people actually scan by. */
export function dayLabel(iso: string): string {
  const date = new Date(iso)
  const today = new Date()
  const days = Math.floor(
    (new Date(today.toDateString()).getTime() - new Date(date.toDateString()).getTime()) / 86_400_000,
  )
  if (days <= 0) return "Today"
  if (days === 1) return "Yesterday"
  if (days < 7) return `${days} days ago`
  return date.toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" })
}

export function ActivityTimeline({ entries }: { entries: TimelineEntry[] }) {
  // Grouped as an ordered list of days, not a map — insertion order is the
  // sort order, and Object.keys on a map of dates does not guarantee it.
  const days: Array<{ label: string; rows: TimelineEntry[] }> = []
  for (const entry of entries) {
    const label = dayLabel(entry.at)
    const last = days[days.length - 1]
    if (last && last.label === label) last.rows.push(entry)
    else days.push({ label, rows: [entry] })
  }

  return (
    <>
      {days.map((day) => (
        <div key={day.label}>
          <p className="ui-label border-b border-outline-variant/50 bg-surface-container/40 px-4 py-1.5">
            {day.label}
          </p>
          <ul className="divide-y divide-outline-variant/50">
            {day.rows.map((entry) => (
              <TimelineRow key={entry.id} entry={entry} />
            ))}
          </ul>
        </div>
      ))}
    </>
  )
}

export function TimelineRow({ entry }: { entry: TimelineEntry }) {
  const Icon = entry.icon
  const time = new Date(entry.at).toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
  })
  const body = (
    <>
      <span className="w-14 shrink-0 text-xs tabular-nums text-on-surface-variant">{time}</span>
      <Icon className={cn("size-4 shrink-0", entry.tone)} />
      <span className="min-w-0 flex-1">
        <span className="text-sm text-on-surface">{entry.title}</span>
        {entry.detail ? (
          <span className="ml-2 text-xs text-on-surface-variant">{entry.detail}</span>
        ) : null}
      </span>
      {entry.meta ? (
        <span className="shrink-0 text-xs tabular-nums text-on-surface-variant">{entry.meta}</span>
      ) : null}
      {entry.href ? (
        <ArrowRight className="size-3.5 shrink-0 text-on-surface-variant/50" />
      ) : null}
    </>
  )
  return (
    <li>
      {entry.href ? (
        <Link
          href={entry.href}
          className="flex items-center gap-3 px-4 py-2.5 transition-colors hover:bg-surface-container/40"
        >
          {body}
        </Link>
      ) : (
        <div className="flex items-center gap-3 px-4 py-2.5">{body}</div>
      )}
    </li>
  )
}
