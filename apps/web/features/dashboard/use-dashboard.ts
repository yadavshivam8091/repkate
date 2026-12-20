"use client"

import { useQuery } from "@tanstack/react-query"
import { relativeTime } from "@/lib/format"

import {
  getDashboard,
  getRecentActivity,
  getRunStats,
  getWorkflowStats,
  type ActivityEvent,
  type ActivityItemOut,
  type ActivityScope,
  type ActivityType,
  type Dashboard,
  type DashboardStat,
  type RunStatsOut,
  type StatId,
  type WorkflowStatsOut,
} from "@/lib/api/dashboard"

/** Query dashboard widgets from the aggregate plus live stats/activity endpoints. */
export function useDashboard() {
  return useQuery({
    queryKey: ["dashboard"],
    queryFn: async () => {
      const [dashboard, workflowStats, runStats, recentActivity] = await Promise.all([
        getDashboard(),
        getWorkflowStats(),
        getRunStats(),
        getRecentActivity(),
      ])

      return mergeDashboard(dashboard, workflowStats, runStats, recentActivity)
    },
    staleTime: 60_000,
  })
}

function mergeDashboard(
  dashboard: Dashboard,
  workflowStats: WorkflowStatsOut,
  runStats: RunStatsOut,
  recentActivity: ActivityItemOut[],
): Dashboard {
  return {
    ...dashboard,
    stats: mergeStats(dashboard, workflowStats, runStats),
    activity: recentActivity.map(mapActivityItem),
  }
}

function mergeStats(
  dashboard: Dashboard,
  workflowStats: WorkflowStatsOut,
  runStats: RunStatsOut,
): DashboardStat[] {
  const actionCount = dashboard.actionItems.length
  const existing = new Map<StatId, DashboardStat>(
    [...DEFAULT_STATS(actionCount), ...dashboard.stats].map((stat): [StatId, DashboardStat] => [
      stat.id,
      stat,
    ]),
  )

  return [
    {
      ...existing.get("live")!,
      value: formatCount(getStatusCount(workflowStats.by_status, ["live", "active"])),
    },
    {
      ...existing.get("runs")!,
      value: formatCount(runStats.total_runs),
    },
    {
      ...existing.get("drafts")!,
      value: formatCount(getStatusCount(workflowStats.by_status, ["draft", "drafts"])),
    },
    {
      ...existing.get("action")!,
      value: formatCount(actionCount),
      urgent: actionCount > 0,
    },
    {
      ...existing.get("success")!,
      value: `${formatPercent(runStats.success_rate)}%`,
    },
  ]
}

function DEFAULT_STATS(actionCount: number): DashboardStat[] {
  return [
    { id: "live", value: "0", tone: "brand" },
    { id: "runs", value: "0", tone: "brand" },
    { id: "drafts", value: "0", tone: "neutral", ctaKey: "reviewDrafts", href: "/workflows" },
    { id: "action", value: formatCount(actionCount), tone: "error", urgent: actionCount > 0 },
    { id: "success", value: "0%", tone: "success" },
  ]
}

function getStatusCount(byStatus: Record<string, number>, keys: string[]): number {
  for (const key of keys) {
    const value = byStatus[key]
    if (typeof value === "number") return value
  }
  return 0
}

function mapActivityItem(item: ActivityItemOut): ActivityEvent {
  const type = getActivityType(item.status)
  return {
    id: item.run_id,
    type,
    scope: getActivityScope(type),
    time: relativeTime(item.started_at),
    detail: formatActivityDetail(item),
  }
}

function getActivityType(status: string): ActivityType {
  const normalized = status.toLowerCase()
  if (["failed", "cancelled", "canceled", "interrupted", "error"].includes(normalized)) {
    return "run_failed"
  }
  if (["running", "queued", "assigned", "waiting_for_user", "retrying"].includes(normalized)) {
    return "run_running"
  }
  return "run_success"
}

function getActivityScope(type: ActivityType): ActivityScope[] {
  return type === "run_failed" ? ["issues"] : []
}

function formatActivityDetail(item: ActivityItemOut): string {
  const status = item.status.replaceAll("_", " ")
  const duration = item.duration_seconds === null ? "" : ` in ${formatDuration(item.duration_seconds)}`
  const completed = item.completed_at ? duration : ""
  return `${item.workflow_name} run ${status}${completed}.`
}

function formatCount(value: number): string {
  return new Intl.NumberFormat("en-US").format(value)
}

function formatPercent(value: number): string {
  return new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 }).format(value)
}

function formatDuration(seconds: number): string {
  if (seconds < 60) return `${Math.round(seconds)}s`

  const minutes = Math.floor(seconds / 60)
  const remainingSeconds = Math.round(seconds % 60)
  if (minutes < 60) {
    return remainingSeconds > 0 ? `${minutes}m ${remainingSeconds}s` : `${minutes}m`
  }

  const hours = Math.floor(minutes / 60)
  const remainingMinutes = minutes % 60
  return remainingMinutes > 0 ? `${hours}h ${remainingMinutes}m` : `${hours}h`
}
