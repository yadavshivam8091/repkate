/**
 * Schedules in words, in both directions.
 *
 * A cron expression is a wire format, not something to put in front of a
 * person — not in a summary and not in a form. Everything the product shows
 * about a schedule comes from `describeSchedule`, and everything a person can
 * choose is built here as a `Schedule` and turned into cron by `toCron` on the
 * way out. `parseCron` is the way back in, so an existing schedule loads into
 * the same picker that created it.
 *
 * The vocabulary is deliberately the shapes real schedules actually use — it
 * covers every expression in the template catalogue. An expression outside it
 * still describes as words, never as the raw string.
 */

export type Schedule =
  /** Every N minutes. */
  | { repeat: "minutes"; every: number }
  /** Every N hours, at `minute` past. `every: 1` is hourly. */
  | { repeat: "hours"; every: number; minute: number }
  /** One or more times a day — `hours: [9, 15]` is twice. */
  | { repeat: "day"; hours: number[]; minute: number }
  /** Monday to Friday only. */
  | { repeat: "weekdays"; hour: number; minute: number }
  /** One day a week, 0 = Sunday. */
  | { repeat: "week"; weekday: number; hour: number; minute: number }
  /** One day a month. */
  | { repeat: "month"; dayOfMonth: number; hour: number; minute: number }

export const DEFAULT_SCHEDULE: Schedule = { repeat: "day", hours: [9], minute: 0 }

/** How a person picks a repeat, in the order the choices get less frequent. */
export const REPEAT_OPTIONS: Array<{ value: Schedule["repeat"]; label: string }> = [
  { value: "minutes", label: "Every few minutes" },
  { value: "hours", label: "Every few hours" },
  { value: "day", label: "Every day" },
  { value: "weekdays", label: "Every weekday" },
  { value: "week", label: "Once a week" },
  { value: "month", label: "Once a month" },
]

export const WEEKDAYS = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
] as const

// ── words → cron ─────────────────────────────────────────────────────────────

export function toCron(schedule: Schedule): string {
  switch (schedule.repeat) {
    case "minutes":
      return `*/${schedule.every} * * * *`
    case "hours":
      return schedule.every === 1
        ? `${schedule.minute} * * * *`
        : `${schedule.minute} */${schedule.every} * * *`
    case "day":
      return `${schedule.minute} ${schedule.hours.join(",")} * * *`
    case "weekdays":
      return `${schedule.minute} ${schedule.hour} * * 1-5`
    case "week":
      return `${schedule.minute} ${schedule.hour} * * ${schedule.weekday}`
    case "month":
      return `${schedule.minute} ${schedule.hour} ${schedule.dayOfMonth} * *`
  }
}

// ── cron → words ─────────────────────────────────────────────────────────────

/** `null` when the expression is outside the vocabulary the picker can edit. */
export function parseCron(expression: string | null | undefined): Schedule | null {
  const parts = (expression ?? "").trim().split(/\s+/)
  if (parts.length !== 5) return null
  const [minute, hour, dayOfMonth, month, weekday] = parts
  if (month !== "*") return null

  const everyMinutes = /^\*\/(\d+)$/.exec(minute)
  if (everyMinutes && hour === "*" && dayOfMonth === "*" && weekday === "*") {
    return { repeat: "minutes", every: Number(everyMinutes[1]) }
  }

  const min = whole(minute)
  if (min == null) return null

  if (dayOfMonth === "*" && weekday === "*") {
    if (hour === "*") return { repeat: "hours", every: 1, minute: min }
    const everyHours = /^\*\/(\d+)$/.exec(hour)
    if (everyHours) return { repeat: "hours", every: Number(everyHours[1]), minute: min }
    const hours = hour.split(",").map(whole)
    if (hours.some((h) => h == null)) return null
    return { repeat: "day", hours: hours as number[], minute: min }
  }

  const hr = whole(hour)
  if (hr == null) return null

  if (dayOfMonth === "*" && weekday === "1-5") {
    return { repeat: "weekdays", hour: hr, minute: min }
  }
  if (dayOfMonth === "*") {
    const day = whole(weekday)
    if (day == null) return null
    return { repeat: "week", weekday: day === 7 ? 0 : day, hour: hr, minute: min }
  }
  if (weekday === "*") {
    const day = whole(dayOfMonth)
    if (day == null) return null
    return { repeat: "month", dayOfMonth: day, hour: hr, minute: min }
  }
  return null
}

/** The one sentence the product is allowed to show about a schedule. */
export function describeSchedule(
  input: string | { cron_expression: string; timezone?: string | null } | null | undefined,
  timezone?: string | null,
): string | null {
  if (!input) return null
  const expression = typeof input === "string" ? input : input.cron_expression
  const zone = typeof input === "string" ? timezone : (timezone ?? input.timezone)
  const schedule = parseCron(expression)
  if (!schedule) return "On a custom schedule"
  return `${describeRepeat(schedule)}${zoneSuffix(zone)}`
}

function describeRepeat(schedule: Schedule): string {
  switch (schedule.repeat) {
    case "minutes":
      return schedule.every === 1 ? "Every minute" : `Every ${schedule.every} minutes`
    case "hours":
      if (schedule.every !== 1) return `Every ${schedule.every} hours`
      return schedule.minute === 0
        ? "Every hour"
        : `Every hour at ${schedule.minute} minutes past`
    case "day": {
      const times = schedule.hours.map((h) => clockTime(h, schedule.minute))
      return `Every day at ${joinWords(times)}`
    }
    case "weekdays":
      return `Every weekday at ${clockTime(schedule.hour, schedule.minute)}`
    case "week":
      return `Every ${WEEKDAYS[schedule.weekday] ?? "week"} at ${clockTime(schedule.hour, schedule.minute)}`
    case "month":
      return `On the ${ordinal(schedule.dayOfMonth)} of every month at ${clockTime(schedule.hour, schedule.minute)}`
  }
}

/** `9:00 AM`. */
export function clockTime(hour: number, minute: number): string {
  const period = hour >= 12 ? "PM" : "AM"
  return `${hour % 12 || 12}:${String(minute).padStart(2, "0")} ${period}`
}

/** `09:00`, for a native `<input type="time">`. */
export function timeValue(hour: number, minute: number): string {
  return `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}`
}

/** IANA zones are wire format too. `Asia/Kolkata` is where every user is. */
export function timezoneLabel(zone: string | null | undefined): string | null {
  if (!zone) return null
  if (zone === "Asia/Kolkata" || zone === "Asia/Calcutta") return "India time"
  if (zone === "UTC" || zone === "Etc/UTC") return "UTC"
  const city = zone.split("/").pop()?.replace(/_/g, " ")
  return city ? `${city} time` : zone
}

function zoneSuffix(zone: string | null | undefined): string {
  const label = timezoneLabel(zone)
  return label ? `, ${label}` : ""
}

function whole(value: string): number | null {
  return /^\d+$/.test(value) ? Number(value) : null
}

function ordinal(day: number): string {
  const suffix =
    day % 10 === 1 && day % 100 !== 11
      ? "st"
      : day % 10 === 2 && day % 100 !== 12
        ? "nd"
        : day % 10 === 3 && day % 100 !== 13
          ? "rd"
          : "th"
  return `${day}${suffix}`
}

function joinWords(values: string[]): string {
  if (values.length <= 1) return values[0] ?? ""
  return `${values.slice(0, -1).join(", ")} and ${values[values.length - 1]}`
}
