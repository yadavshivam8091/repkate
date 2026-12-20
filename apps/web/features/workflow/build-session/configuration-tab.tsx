"use client";

import { useState } from "react";
import { useTranslations } from "next-intl";
import { toast } from "sonner";
import {
  CalendarClock,
  Loader2,
  PauseCircle,
  PlayCircle,
  Plus,
  SlidersHorizontal,
  Trash2,
  X,
} from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  cancelSchedule,
  createSchedule,
  deleteSchedule,
  pauseSchedule,
  resumeSchedule,
  type Schedule,
} from "@/lib/api/schedules";
import { ScheduleFields } from "@/components/schedule-fields";
import {
  DEFAULT_SCHEDULE,
  describeSchedule,
  timezoneLabel,
  toCron,
  type Schedule as ScheduleChoice,
} from "@/lib/schedule";
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json";
import { cn } from "@/lib/utils";
import { ConfigRow, ScheduleStatusChip } from "./config-rows";
import { SectionHeader } from "./panel-header";

/**
 * Inputs, triggers and schedules — the Configuration tab.
 *
 * Split out of `BuildSessionScreen`, which held the screen plus three panels in
 * one 1,300-line file. Schedules are edited HERE and nowhere else, which is why
 * the canvas's trigger panel points at this tab for them.
 */
export function ConfigurationTab({
  workflow,
  workflowId,
  schedules,
  hasPendingDraft,
  onSchedulesChange,
}: {
  workflow: WorkflowJson;
  workflowId: string | null;
  schedules: Schedule[];
  hasPendingDraft: boolean;
  onSchedulesChange: (s: Schedule[]) => void;
}) {
  const t = useTranslations("buildSession");
  const tc = useTranslations("common");
  const [actioningId, setActioningId] = useState<string | null>(null);
  const [showAddForm, setShowAddForm] = useState(false);
  const [newSchedule, setNewSchedule] = useState<ScheduleChoice>(DEFAULT_SCHEDULE);
  const [newTimezone, setNewTimezone] = useState("Asia/Kolkata");
  const [addingSchedule, setAddingSchedule] = useState(false);

  const handleCancel = async (s: Schedule) => {
    if (actioningId) return;
    setActioningId(s.id);
    try {
      const updated = await cancelSchedule(s.id);
      onSchedulesChange(schedules.map((row) => (row.id === s.id ? updated : row)));
      toast.success("Schedule canceled");
    } catch {
      toast.error("Failed to cancel schedule");
    } finally {
      setActioningId(null);
    }
  };

  const handleDelete = async (s: Schedule) => {
    if (actioningId) return;
    setActioningId(s.id);
    try {
      await deleteSchedule(s.id);
      onSchedulesChange(schedules.filter((row) => row.id !== s.id));
      toast.success("Schedule deleted");
    } catch {
      toast.error("Failed to delete schedule");
    } finally {
      setActioningId(null);
    }
  };

  const handlePause = async (s: Schedule) => {
    if (actioningId) return;
    setActioningId(s.id);
    try {
      const updated = await pauseSchedule(s.id);
      onSchedulesChange(schedules.map((row) => (row.id === s.id ? updated : row)));
      toast.success("Schedule paused");
    } catch {
      toast.error("Failed to pause schedule");
    } finally {
      setActioningId(null);
    }
  };

  const handleResume = async (s: Schedule) => {
    if (actioningId) return;
    setActioningId(s.id);
    try {
      const updated = await resumeSchedule(s.id);
      onSchedulesChange(schedules.map((row) => (row.id === s.id ? updated : row)));
      toast.success("Schedule resumed");
    } catch {
      toast.error("Failed to resume schedule");
    } finally {
      setActioningId(null);
    }
  };

  const handleAddSchedule = async (e: React.FormEvent) => {
    e.preventDefault();
    if (addingSchedule || !workflowId) return;
    setAddingSchedule(true);
    try {
      const created = await createSchedule({
        workflow_id: workflowId,
        cron_expression: toCron(newSchedule),
        timezone: newTimezone.trim() || "Asia/Kolkata",
      });
      onSchedulesChange([...schedules, created]);
      setNewSchedule(DEFAULT_SCHEDULE);
      setShowAddForm(false);
      toast.success("Schedule created");
    } catch {
      toast.error("Failed to create schedule");
    } finally {
      setAddingSchedule(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-2xl px-6 py-8">
      <SectionHeader
        icon={SlidersHorizontal}
        title={t("inputs")}
        subtitle={t("inputsSubtitle")}
      />
      <div className="flex flex-col gap-2">
        {(workflow.inputs ?? []).map((input) => (
          <ConfigRow
            key={input.name}
            label={input.label ?? input.name}
            detail={input.name}
            status={
              <span className="text-xs text-on-surface-variant">
                {input.type ?? "string"}
                {input.required ? ` · ${tc("required")}` : ""}
              </span>
            }
          />
        ))}
      </div>

      <div className="mt-8">
        <SectionHeader
          icon={CalendarClock}
          title={t("schedule")}
          subtitle={t("scheduleSubtitle")}
        />
        {hasPendingDraft && workflow.scheduler ? (
          <ConfigRow
            label="Draft schedule"
            detail={describeSchedule(workflow.scheduler) ?? ""}
            status={
              <span className="rounded-full bg-primary/12 px-2 py-0.5 text-[11px] font-medium text-primary">
                Pending publish
              </span>
            }
          />
        ) : null}
        {schedules.length > 0 ? (
          <div className="flex flex-col gap-1">
            {hasPendingDraft ? (
              <p className="pb-1 pt-3 text-xs font-medium text-on-surface-variant">
                Live schedule
              </p>
            ) : null}
            {schedules.map((s) => {
              const isActioning = actioningId === s.id;
              return (
                <ConfigRow
                  key={s.id}
                  label={describeSchedule(s.cron_expression) ?? ""}
                  detail={timezoneLabel(s.timezone) ?? ""}
                  status={<ScheduleStatusChip status={s.status} />}
                  actions={
                    <>
                      {s.status === "active" && (
                        <ScheduleActionButton
                          icon={PauseCircle}
                          busy={isActioning}
                          onClick={() => void handlePause(s)}
                          label="Pause schedule"
                          className="text-on-surface-variant hover:text-on-surface"
                        />
                      )}
                      {s.status === "paused" && (
                        <ScheduleActionButton
                          icon={PlayCircle}
                          busy={isActioning}
                          onClick={() => void handleResume(s)}
                          label="Resume schedule"
                          className="text-primary hover:text-primary"
                        />
                      )}
                      {(s.status === "active" || s.status === "paused") && (
                        <ScheduleActionButton
                          icon={X}
                          busy={isActioning}
                          onClick={() => void handleCancel(s)}
                          label="Cancel schedule"
                        />
                      )}
                      {s.status === "canceled" && (
                        <ScheduleActionButton
                          icon={Trash2}
                          busy={isActioning}
                          onClick={() => void handleDelete(s)}
                          label="Delete schedule"
                          className="text-destructive hover:text-destructive"
                        />
                      )}
                    </>
                  }
                />
              );
            })}
          </div>
        ) : workflow?.scheduler && !hasPendingDraft ? (
          <span className="text-sm text-on-surface-variant">
            {describeSchedule(workflow.scheduler)}
          </span>
        ) : !hasPendingDraft ? (
          workflow.triggers?.[0]?.capabilityRef ? (
            // Event-triggered workflows have no schedule by design — show the event.
            <span className="text-sm text-on-surface-variant">
              Runs when: {eventTriggerLabel(workflow.triggers[0].capabilityRef)}
            </span>
          ) : (
            <span className="text-sm text-muted-foreground">
              No schedule configured
            </span>
          )
        ) : null}

        {/* Add Schedule */}
        {workflowId && (
          showAddForm ? (
            <form
              onSubmit={(e) => void handleAddSchedule(e)}
              className="mt-3 flex flex-col gap-3 rounded-lg border border-outline-variant bg-surface-container-lowest p-4"
            >
              <div className="flex flex-col gap-1.5">
                <Label className="text-xs">When it should run</Label>
                <ScheduleFields
                  schedule={newSchedule}
                  timezone={newTimezone}
                  onChange={setNewSchedule}
                />
              </div>
              <div className="flex flex-col gap-1.5">
                <Label htmlFor="sched-tz" className="text-xs">
                  Timezone
                </Label>
                <Input
                  id="sched-tz"
                  placeholder="Asia/Kolkata"
                  value={newTimezone}
                  onChange={(e) => setNewTimezone(e.target.value)}
                  className="text-xs"
                />
              </div>
              <div className="flex justify-end gap-2">
                <Button
 type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setShowAddForm(false)}
                  disabled={addingSchedule}
                >
                  Cancel
                </Button>
                <Button
 type="submit"
                  size="sm"
                  disabled={addingSchedule}>
                  {addingSchedule && <Loader2 className="animate-spin" />}
                  Save Schedule
                </Button>
              </div>
            </form>
          ) : (
            <Button
 type="button"
              size="sm"
              variant="outline"
              className="mt-3 gap-1.5"
              onClick={() => setShowAddForm(true)}
            >
              <Plus />
              Add Schedule
            </Button>
          )
        )}
      </div>
    </div>
  );
}

/** "connector.gmail.gmail_new_email_received" → "Gmail new email received". */
function eventTriggerLabel(ref: string): string {
  const [, provider, action] = ref.split(".");
  const words = (action ?? "").replace(/[-_]+/g, " ").trim();
  const name = provider ? provider.replace(/^\w/, (c) => c.toUpperCase()) : "";
  return [name, words].filter(Boolean).join(" ") || "app event";
}

function ScheduleActionButton({
  icon: Icon,
  busy,
  onClick,
  label,
  className,
}: {
  icon: typeof PauseCircle;
  busy: boolean;
  onClick: () => void;
  label: string;
  className?: string;
}) {
  return (
    <Button
 size="sm"
      variant="ghost"
      disabled={busy}
      onClick={onClick}
      aria-label={label}
      className={cn("h-7 w-7 p-0", className)}>
      {busy ? (
        <Loader2 className="animate-spin" />
      ) : (
        <Icon />
      )}
    </Button>
  );
}

