"use client";

/**
 * Shared row primitives for the build-session Configuration and Permissions
 * tabs: one bordered row shell (label + detail left, chip + actions right)
 * instead of the per-tab copies that had already started to drift.
 */

import type { ReactNode } from "react";

import { StatusChip } from "@/components/ui/status-chip";
import { SCHEDULE_STATUS_META, statusMeta } from "@/lib/status";

export function ConfigRow({
  label,
  detail,
  status,
  actions,
}: {
  label: ReactNode;
  detail?: ReactNode;
  status?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className="flex items-center justify-between rounded-lg border border-outline-variant bg-surface-container-lowest px-4 py-3">
      <div className="flex min-w-0 flex-col gap-0.5">
        <span className="text-sm font-medium text-on-surface">{label}</span>
        {detail != null ? (
          <span className="text-xs text-on-surface-variant">{detail}</span>
        ) : null}
      </div>
      <div className="flex items-center gap-2">
        {status}
        {actions}
      </div>
    </div>
  );
}

/** Schedule status pill — meta-driven ("canceled" falls back to the neutral chip). */
export function ScheduleStatusChip({ status }: { status: string }) {
  return (
    <StatusChip
      meta={statusMeta(SCHEDULE_STATUS_META, status, "cancelled")}
      size="xs"
    />
  );
}
