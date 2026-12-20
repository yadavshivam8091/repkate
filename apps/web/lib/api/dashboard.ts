import { apiGet } from "@/lib/api/client"

/**
 * Dashboard view-model. Shape mirrors `GET /api/v1/dashboard` (plus a few focused
 * endpoints) — pure serializable data, no React/icons. Components map the string
 * `type`/`status`/`tone` enums to icons + theme tokens. Workflow-specific copy
 * (names, error strings, relative times) is DATA and stays here; all chrome is
 * translated in the view.
 */

/** `apps` is composed CLIENT-SIDE from the apps list, not sent by the
 *  dashboard endpoint — see features/dashboard/index.tsx. */
export type StatId = "live" | "runs" | "drafts" | "action" | "success" | "apps"
export type StatTone = "brand" | "neutral" | "success" | "warning" | "error"

export type DashboardStat = {
  id: StatId
  value: string
  /** Optional delta chip, e.g. "+12%". Data — rendered verbatim. */
  trend?: string
  /** Set only for CLIENT-COMPOSED notes ("All good", "Needs review"). A note is
   *  not a delta, so the card renders it without a trend arrow and takes its
   *  colour from here instead of from the sign. The API never sends this. */
  trendTone?: "positive" | "warning" | "neutral" 
  tone: StatTone
  /** Highlight the card (red ring + "Urgent" badge). */
  urgent?: boolean
  /** Optional inline CTA (key into the `stats` catalog) + where it links. */
  ctaKey?: string
  href?: string
}

export type ActionType =
  | "missing_connection"
  | "gate_awaiting"
  | "failed_deploy"
  | "expiring_credential"

export type ActionItem = {
  id: string
  type: ActionType
  title: string
  detail: string
  /** Shows the inline Resume CTA. */
  actionable?: boolean
  href?: string
}

export type HealthStatus = "ready" | "degraded" | "failed"
export type HealthUnit = "units" | "nodes" | "issues"

export type HealthMetric = {
  id: string
  value: string
  unit: HealthUnit
  status: HealthStatus
}

export type ActivityType =
  | "deploy_success"
  | "run_success"
  | "run_running"
  | "job_edited"
  | "draft_created"
  | "run_failed"

/** Which header tab(s) an event belongs to. The "Live" tab shows everything. */
export type ActivityScope = "drafts" | "issues"

export type ActivityEvent = {
  id: string
  type: ActivityType
  scope: ActivityScope[]
  time: string
  detail: string
}

export type GenStatus = "success" | "failed"

export type GeneratedReport = {
  id: string
  name: string
  status: GenStatus
  time: string
  error?: string
}

export type ThroughputDay = { label: string; value: number }
export type Throughput = { total: string; days: ThroughputDay[] }

export type TopWorkflow = {
  id: string
  name: string
  runs: number
  successRate: number
  /** What set the most recent run going. */
  trigger?: "schedule" | "webhook" | "manual" | string | null
  /** Pre-formatted server-side ("2h ago") so every consumer agrees. */
  lastActive?: string | null
  /** The WORKFLOW's badge, not the last run's outcome. */
  status?: string | null
}

export type QuickActionType = "new_workflow" | "browse_templates" | "view_runs"
export type QuickAction = { id: string; type: QuickActionType; href: string }

export type Dashboard = {
  stats: DashboardStat[]
  actionItems: ActionItem[]
  systemHealth: HealthMetric[]
  activity: ActivityEvent[]
  recentlyGenerated: GeneratedReport[]
  throughput: Throughput
  topWorkflows: TopWorkflow[]
  quickActions: QuickAction[]
}

export type WorkflowStatsOut = {
  total: number
  by_status: Record<string, number>
}

export type RunStatsOut = {
  total_runs: number
  successful: number
  failed: number
  running: number
  success_rate: number
  avg_duration_seconds: number | null
}

export type ActivityItemOut = {
  run_id: string
  workflow_id: string
  workflow_name: string
  status: string
  started_at: string
  completed_at: string | null
  duration_seconds: number | null
}

/**
 * GET /api/v1/dashboard — the composed analytics view-model. The backend returns
 * this exact (camelCase) shape, so it passes straight through.
 */
export async function getDashboard(): Promise<Dashboard> {
  return apiGet<Dashboard>("/api/v1/dashboard")
}

/** GET /api/v1/dashboard/workflow-stats */
export async function getWorkflowStats(): Promise<WorkflowStatsOut> {
  return apiGet<WorkflowStatsOut>("/api/v1/dashboard/workflow-stats")
}

/** GET /api/v1/dashboard/run-stats */
export async function getRunStats(): Promise<RunStatsOut> {
  return apiGet<RunStatsOut>("/api/v1/dashboard/run-stats")
}

/** GET /api/v1/dashboard/recent-activity */
export async function getRecentActivity(): Promise<ActivityItemOut[]> {
  return apiGet<ActivityItemOut[]>("/api/v1/dashboard/recent-activity")
}
