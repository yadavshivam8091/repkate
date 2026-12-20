"use client"

import { useState } from "react"
import { CalendarClock, MousePointerClick, Zap } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import { createSchedule, type Schedule } from "@/lib/api/schedules"
import { ScheduleFields } from "@/components/schedule-fields"
import { DEFAULT_SCHEDULE, toCron, type Schedule as ScheduleChoice } from "@/lib/schedule"

import { applyOperations } from "./authoring"
import { AddStepPanel } from "./add-step-panel"
import { usePendingEditsCtx } from "./use-pending-edits"

/**
 * What starts this workflow — in the right sheet, the same panel a step opens
 * into.
 *
 * Three kinds of answer, each answered HERE: an app event (connector-first, the
 * same picker a step uses), a schedule (set inline), or "only when I run it".
 * Choosing an event CHANGES the trigger — `replace_all` drops whatever started
 * the workflow before, because this panel's sentence is "this is what starts it
 * now". Without that, switching kinds stacked the new trigger beside the old
 * one and the card kept summarising the old one — the "change does nothing" bug.
 */
export function TriggerPanel({
  workflowId,
  current,
  title = "What starts this",
  onDone,
  onCreated,
  onScheduleAdded,
  onCancel,
}: {
  workflowId: string | null
  current: string | null
  /** The heading, so the sheet says the same words as the thing that opened it
   *  — the agent stage's row reads "When it works". */
  title?: string
  onDone: () => void
  /** A schedule set with nothing built yet CREATES the workflow, and the
   *  session has to be pointed at it. */
  onCreated?: (workflowId: string) => void
  onScheduleAdded?: (schedule: Schedule) => void
  onCancel: () => void
}) {
  const [choosing, setChoosing] = useState<"event" | "schedule" | null>(null)
  const pending = usePendingEditsCtx()

  if (choosing === "event") {
    return (
      <AddStepPanel
        kind="trigger"
        title={title}
        onPick={({ capabilityRef }) => {
          // Buffered like every other edit; persists with the next Save.
          pending.push({
            op: "add_trigger",
            capability_ref: capabilityRef,
            replace_all: true,
            input: {},
          } as WorkflowOperation)
          onDone()
        }}
        onCancel={() => setChoosing(null)}
      />
    )
  }

  if (choosing === "schedule") {
    return (
      <SchedulePicker
        workflowId={workflowId}
        onCreated={onCreated}
        onAdded={(schedule) => {
          onScheduleAdded?.(schedule)
          onDone()
        }}
        onCancel={() => setChoosing(null)}
      />
    )
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="ui-label">{title}</span>
        <button
          type="button"
          onClick={onCancel}
          className="text-xs text-on-surface-variant underline-offset-2 hover:underline"
        >
          Cancel
        </button>
      </div>
      {current ? (
        <p className="mt-1.5 text-xs text-on-surface-variant">
          Currently <span className="font-medium text-on-surface">{current.split(".").pop()}</span>.
          Picking again replaces it.
        </p>
      ) : null}

      <TriggerChoice
        icon={Zap}
        title="When something happens in an app"
        body="A new email, a new row, a message — it runs each time that happens."
        onSelect={() => setChoosing("event")}
      />
      <TriggerChoice
        icon={CalendarClock}
        title="On a schedule"
        body="Every hour, every morning, every Monday — pick a time and it runs itself."
        onSelect={() => setChoosing("schedule")}
      />
      <TriggerChoice
        icon={MousePointerClick}
        title="Only when I run it"
        body="Leave it as it is. You start it yourself, from its own page."
        onSelect={onCancel}
      />
    </div>
  )
}

function TriggerChoice({
  icon: Icon,
  title,
  body,
  onSelect,
}: {
  icon: typeof Zap
  title: string
  body: string
  onSelect: () => void
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      className="mt-2 flex flex-col gap-1 rounded-xl border border-outline-variant bg-card p-3 text-left transition-colors hover:border-primary"
    >
      <span className="flex items-center gap-2 text-xs font-medium text-on-surface">
        <Icon className="size-3.5 text-primary" />
        {title}
      </span>
      <span className="text-[11px] leading-relaxed text-on-surface-variant">{body}</span>
    </button>
  )
}

/**
 * A schedule, set here rather than pointed at.
 *
 * A schedule hangs off a PERSISTED workflow (it is its own API, not a document
 * operation), so this flushes the pending buffer first — which also creates the
 * workflow when nothing is saved yet — and only then writes the schedule.
 */
function SchedulePicker({
  workflowId,
  onCreated,
  onAdded,
  onCancel,
}: {
  workflowId: string | null
  onCreated?: (workflowId: string) => void
  onAdded: (schedule: Schedule) => void
  onCancel: () => void
}) {
  const [schedule, setSchedule] = useState<ScheduleChoice>(DEFAULT_SCHEDULE)
  const [busy, setBusy] = useState(false)
  const pending = usePendingEditsCtx()
  /** The user's own timezone — a schedule they read as "9am" should fire at 9am
   *  where they are, not where the server is. */
  const [timezone, setTimezone] = useState(
    () => Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Kolkata",
  )

  const save = async () => {
    if (busy) return
    setBusy(true)
    try {
      // Land the buffered steps first; on a brand-new workflow this creates it.
      // A rejected flush stops here with the buffer intact.
      let target = workflowId
      if (pending.dirty) {
        target = await pending.save()
        if (!target) return
      }
      if (!target) {
        const created = await applyOperations(null, [
          { op: "rename_workflow", name: "New Workflow" } as WorkflowOperation,
        ])
        target = created?.workflow_id ?? null
        if (!target) return
      }
      const saved = await createSchedule({
        workflow_id: target,
        cron_expression: toCron(schedule),
        timezone: timezone.trim() || "Asia/Kolkata",
      })
      toast.success("Schedule set")
      // Bind first when this call created the workflow: the screen is still
      // pointed at a session with no workflow behind it.
      if (!workflowId) onCreated?.(target)
      onAdded(saved)
    } catch {
      toast.error("Couldn't set that schedule")
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="ui-label">Run it on a schedule</span>
        <button
          type="button"
          onClick={onCancel}
          className="text-xs text-on-surface-variant underline-offset-2 hover:underline"
        >
          Back
        </button>
      </div>

      <ScheduleFields
        className="mt-3"
        schedule={schedule}
        timezone={timezone}
        onChange={setSchedule}
      />

      <label className="mt-3 flex flex-col gap-1">
        <span className="text-[11px] font-medium text-on-surface">Timezone</span>
        <Input
          value={timezone}
          onChange={(event) => setTimezone(event.target.value)}
          className="h-8 text-[11px]"
        />
      </label>

      <Button size="sm" className="mt-3" disabled={busy} onClick={() => void save()}>
        {busy ? <Spinner /> : <CalendarClock />}
        Set this schedule
      </Button>
    </div>
  )
}
