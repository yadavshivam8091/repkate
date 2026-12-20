/**
 * THE formatting module — every date/time/duration/id formatter in the app.
 *
 * One locale, one set of rules. Features import from here; defining a local
 * `formatX` in a feature file is a code smell (the audit found 9 drifting
 * copies, including an en-IN vs en-US locale split).
 */

export const APP_LOCALE = "en-IN"

/** "02 Jul, 7:45 pm" — pass extra Intl options to add year/seconds etc. */
export function formatDateTime(
  iso: string | null | undefined,
  opts: Intl.DateTimeFormatOptions = {},
): string {
  if (!iso) return "—"
  return new Date(iso).toLocaleString(APP_LOCALE, {
    day: "2-digit",
    month: "short",
    hour: "numeric",
    minute: "2-digit",
    ...opts,
  })
}

/** "7:45 pm" */
export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "—"
  return new Date(iso).toLocaleTimeString(APP_LOCALE, { hour: "numeric", minute: "2-digit" })
}

/** "02 Jul" */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return ""
  return new Date(iso).toLocaleDateString(APP_LOCALE, { day: "2-digit", month: "short" })
}

/** "just now" · "4m" · "3h" · "2d" — compact age for feeds. */
/** "7:45:12 pm" — activity feeds / event timestamps. */
export function formatClockTime(iso: string): string {
  return new Date(iso).toLocaleTimeString(APP_LOCALE, {
    hour: "numeric",
    minute: "2-digit",
    second: "2-digit",
  })
}

/** "3m 05s" from an ISO pair; open-ended (null end) measures to now. */
export function formatDuration(
  startedAt: string | null | undefined,
  endedAt: string | null | undefined,
): string {
  if (!startedAt) return "—"
  const end = endedAt ? new Date(endedAt).getTime() : Date.now()
  const secs = Math.max(0, Math.round((end - new Date(startedAt).getTime()) / 1000))
  return formatDurationSeconds(secs)
}

/** "3m 05s" / "45s" */
export function formatDurationSeconds(secs: number): string {
  if (secs < 60) return `${secs}s`
  const m = Math.floor(secs / 60)
  const s = secs % 60
  return `${m}m ${String(s).padStart(2, "0")}s`
}

/**
 * "just now" · "5m ago" · "3h ago" · "2d ago", then a date.
 *
 * The one relative formatter. There were two in this file — this and a
 * `formatRelativeTime` that said "5m" without the "ago" and did not guard an
 * unparseable timestamp, so the same age rendered two ways depending on which
 * screen you were on.
 */
export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "—"
  const then = new Date(iso).getTime()
  // Without this an unparseable timestamp fell through to `formatDate` and
  // rendered "Invalid Date". Both hand-rolled copies of this function guarded
  // it; the shared one did not, which is a good argument for having one.
  if (!Number.isFinite(then)) return "—"
  const diff = Date.now() - then
  const mins = Math.round(diff / 60_000)
  if (mins < 1) return "just now"
  if (mins < 60) return `${mins}m ago`
  const hours = Math.round(mins / 60)
  if (hours < 24) return `${hours}h ago`
  const days = Math.round(hours / 24)
  if (days < 7) return `${days}d ago`
  return formatDate(iso)
}

/** Last-N id fragment for display ("…d0nc1ee1"). */
export function shortId(id: string, len = 8): string {
  return id.slice(-len)
}

/** "1,204" */
export function formatCount(n: number): string {
  return n.toLocaleString(APP_LOCALE)
}

/** "93%" */
export function formatPercent(n: number): string {
  return `${Math.round(n)}%`
}

/** "webhook" → "Webhook", "api_call" → "Api call" — a run's `trigger_source`
 *  arrives as a raw enum value and is shown verbatim in two timelines. */
export function formatTriggerSource(source: string | null | undefined): string | null {
  if (!source) return null
  const spaced = source.replace(/[_-]+/g, " ")
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

/** "₹10,63,050" — Indian grouping, whole rupees. A value that is not a number
 *  comes back as its own text rather than "₹NaN": the spec validator keeps
 *  `money` columns on numeric bindings, but stored rows predating a spec edit
 *  can still hold anything. */
export function formatINR(value: unknown): string {
  // Absent is a blank, never ₹0 — Number(null) is 0, and a missing amount
  // rendered as zero rupees is a wrong figure, not a formatting choice.
  if (value === null || value === undefined || value === "") return "—"
  const amount = typeof value === "number" ? value : Number(value)
  if (!Number.isFinite(amount)) return String(value)
  return `₹${Math.round(amount).toLocaleString(APP_LOCALE)}`
}
