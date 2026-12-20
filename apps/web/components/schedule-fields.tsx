"use client"

import { Plus, X } from "lucide-react"

import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import {
  DEFAULT_SCHEDULE,
  describeSchedule,
  REPEAT_OPTIONS,
  timeValue,
  toCron,
  WEEKDAYS,
  type Schedule,
} from "@/lib/schedule"
import { cn } from "@/lib/utils"

const MINUTE_STEPS = [5, 10, 15, 30]
const HOUR_STEPS = [1, 2, 3, 4, 6, 8, 12]

/**
 * The one way a schedule is chosen anywhere in the product.
 *
 * Every control here is in words and clock time; the cron the backend wants is
 * derived by `toCron` on the way out. The sentence at the bottom is the whole
 * point — the person reads back exactly what they just set, so they never have
 * to trust an expression to know when this runs.
 */
export function ScheduleFields({
  schedule,
  timezone,
  disabled,
  onChange,
  className,
}: {
  schedule: Schedule
  timezone?: string | null
  disabled?: boolean
  onChange: (schedule: Schedule) => void
  className?: string
}) {
  const hours = schedule.repeat === "day" ? schedule.hours : []
  const minute = "minute" in schedule ? schedule.minute : 0

  /** Switching repeat keeps the time of day, which is what the person meant. */
  const changeRepeat = (repeat: Schedule["repeat"]) => {
    const hour = schedule.repeat === "day" ? (schedule.hours[0] ?? 9) : "hour" in schedule ? schedule.hour : 9
    switch (repeat) {
      case "minutes":
        return onChange({ repeat, every: 15 })
      case "hours":
        return onChange({ repeat, every: 4, minute })
      case "day":
        return onChange({ repeat, hours: [hour], minute })
      case "weekdays":
        return onChange({ repeat, hour, minute })
      case "week":
        return onChange({ repeat, weekday: 1, hour, minute })
      case "month":
        return onChange({ repeat, dayOfMonth: 1, hour, minute })
    }
  }

  const setTime = (index: number, value: string) => {
    const [h, m] = value.split(":").map(Number)
    if (!Number.isFinite(h) || !Number.isFinite(m)) return
    if (schedule.repeat === "day") {
      const next = [...schedule.hours]
      next[index] = h
      // ponytail: cron carries one minute for all of a day's times, so the
      // minute follows whichever time was last edited. The sentence below
      // shows the result, so it is never a silent change.
      return onChange({ ...schedule, hours: next, minute: m })
    }
    if (schedule.repeat === "weekdays" || schedule.repeat === "week" || schedule.repeat === "month") {
      return onChange({ ...schedule, hour: h, minute: m })
    }
  }

  return (
    <div className={cn("flex flex-col gap-2", className)}>
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <Select value={schedule.repeat} disabled={disabled} onValueChange={(v) => changeRepeat(v as Schedule["repeat"])}>
          <SelectTrigger className="w-[160px]">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {REPEAT_OPTIONS.map((option) => (
              <SelectItem key={option.value} value={option.value}>
                {option.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {schedule.repeat === "minutes" ? (
          <>
            <span className="text-on-surface-variant">every</span>
            <NumberSelect
              value={schedule.every}
              options={MINUTE_STEPS}
              disabled={disabled}
              onChange={(every) => onChange({ ...schedule, every })}
            />
            <span className="text-on-surface-variant">minutes</span>
          </>
        ) : null}

        {schedule.repeat === "hours" ? (
          <>
            <span className="text-on-surface-variant">every</span>
            <NumberSelect
              value={schedule.every}
              options={HOUR_STEPS}
              disabled={disabled}
              onChange={(every) => onChange({ ...schedule, every })}
            />
            <span className="text-on-surface-variant">hours</span>
          </>
        ) : null}

        {schedule.repeat === "week" ? (
          <>
            <span className="text-on-surface-variant">on</span>
            <Select
              value={String(schedule.weekday)}
              disabled={disabled}
              onValueChange={(v) => onChange({ ...schedule, weekday: Number(v) })}
            >
              <SelectTrigger className="w-[130px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {WEEKDAYS.map((day, index) => (
                  <SelectItem key={day} value={String(index)}>
                    {day}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </>
        ) : null}

        {schedule.repeat === "month" ? (
          <>
            <span className="text-on-surface-variant">on the</span>
            <Select
              value={String(schedule.dayOfMonth)}
              disabled={disabled}
              onValueChange={(v) => onChange({ ...schedule, dayOfMonth: Number(v) })}
            >
              <SelectTrigger className="w-[90px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {Array.from({ length: 28 }, (_, i) => i + 1).map((day) => (
                  <SelectItem key={day} value={String(day)}>
                    {day}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </>
        ) : null}

        {schedule.repeat === "weekdays" || schedule.repeat === "week" || schedule.repeat === "month" ? (
          <>
            <span className="text-on-surface-variant">at</span>
            <TimeInput value={timeValue(schedule.hour, minute)} disabled={disabled} onChange={(v) => setTime(0, v)} />
          </>
        ) : null}

        {schedule.repeat === "day" ? (
          <>
            <span className="text-on-surface-variant">at</span>
            {hours.map((hour, index) => (
              <span key={`${hour}-${index}`} className="flex items-center gap-1">
                <TimeInput value={timeValue(hour, minute)} disabled={disabled} onChange={(v) => setTime(index, v)} />
                {hours.length > 1 ? (
                  <button
                    type="button"
                    disabled={disabled}
                    aria-label="Remove this time"
                    onClick={() => onChange({ ...schedule, hours: hours.filter((_, i) => i !== index) })}
                    className="text-on-surface-variant hover:text-on-surface"
                  >
                    <X className="size-3.5" />
                  </button>
                ) : null}
              </span>
            ))}
            {hours.length < 6 ? (
              <button
                type="button"
                disabled={disabled}
                onClick={() =>
                  onChange({
                    ...schedule,
                    hours: [...hours, Math.min(23, (hours[hours.length - 1] ?? 9) + 6)].sort((a, b) => a - b),
                  })
                }
                className="flex items-center gap-1 text-xs text-primary hover:underline"
              >
                <Plus className="size-3" />
                Add a time
              </button>
            ) : null}
          </>
        ) : null}
      </div>

      <p className="text-xs text-on-surface-variant">{describeSchedule(toCron(schedule), timezone)}</p>
    </div>
  )
}

export { DEFAULT_SCHEDULE }

function TimeInput({
  value,
  disabled,
  onChange,
}: {
  value: string
  disabled?: boolean
  onChange: (value: string) => void
}) {
  return (
    <Input
      type="time"
      value={value}
      disabled={disabled}
      onChange={(event) => onChange(event.target.value)}
      className="h-9 w-[110px] text-[13px]"
    />
  )
}

function NumberSelect({
  value,
  options,
  disabled,
  onChange,
}: {
  value: number
  options: number[]
  disabled?: boolean
  onChange: (value: number) => void
}) {
  const choices = options.includes(value) ? options : [...options, value].sort((a, b) => a - b)
  return (
    <Select value={String(value)} disabled={disabled} onValueChange={(v) => onChange(Number(v))}>
      <SelectTrigger className="w-[80px]">
        <SelectValue />
      </SelectTrigger>
      <SelectContent>
        {choices.map((option) => (
          <SelectItem key={option} value={String(option)}>
            {option}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
