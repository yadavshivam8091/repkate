/**
 * THE status→visual source of truth.
 *
 * Every status family (run, run-step, workflow badge) maps to ONE `StatusMeta`
 * here, rendered everywhere by `<StatusChip>`. The audit found nine local maps
 * with already-drifting palettes — adding a status or changing a color happens
 * in this file and nowhere else.
 */

import {
  Ban,
  CheckCircle2,
  Circle,
  CircleSlash,
  Clock,
  Loader2,
  XCircle,
  type LucideIcon,
} from "lucide-react"

export interface StatusMeta {
  label: string
  icon?: LucideIcon
  /** Pill/badge classes (border + bg + text). */
  chip: string
  /** Solid accent (list dots, progress bars). */
  dot: string
  /** Icon-only tint (plain contexts without a pill). */
  text: string
  spin?: boolean
}

/** Defensive lookup for values arriving from the wire. */
export function statusMeta<K extends string>(
  map: Record<K, StatusMeta>,
  key: string | null | undefined,
  fallback: K,
): StatusMeta {
  return map[(key ?? fallback) as K] ?? map[fallback]
}

// ─── Shared palette fragments (chips stay consistent across families) ────────
const GREEN = "border-emerald-500/20 bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
const RED = "border-red-500/20 bg-red-500/10 text-red-500"
const AMBER = "border-amber-500/20 bg-amber-500/10 text-amber-600 dark:text-amber-400"
const BRAND = "border-primary/20 bg-primary/10 text-primary"
const NEUTRAL = "border-outline-variant bg-surface-container text-on-surface-variant"

// ─── Runs (BE statuses) ───────────────────────────────────────────────────────
export type RunStatusKey =
  | "queued"
  | "running"
  | "waiting_approval"
  | "completed"
  | "failed"
  | "cancelled"
  | "skipped"

export const RUN_STATUS_META: Record<RunStatusKey, StatusMeta> = {
  completed: { label: "Completed", icon: CheckCircle2, chip: GREEN, dot: "bg-emerald-500", text: "text-emerald-500" },
  running: { label: "Running", icon: Loader2, chip: BRAND, dot: "bg-primary", text: "text-primary", spin: true },
  waiting_approval: { label: "Waiting for approval", icon: Clock, chip: AMBER, dot: "bg-amber-400", text: "text-amber-500" },
  queued: { label: "Queued", icon: Clock, chip: NEUTRAL, dot: "bg-slate-400", text: "text-on-surface-variant" },
  failed: { label: "Failed", icon: XCircle, chip: RED, dot: "bg-red-500", text: "text-red-500" },
  cancelled: { label: "Cancelled", icon: Ban, chip: RED, dot: "bg-red-500", text: "text-red-500" },
  skipped: { label: "Skipped", icon: CircleSlash, chip: NEUTRAL, dot: "bg-slate-300", text: "text-on-surface-variant" },
}

/** Display-label variant for view-models that collapse statuses (runs table). */
export type RunStatusLabelKey = "Completed" | "Failed" | "Running" | "Waiting" | "Queued" | "Skipped"



// ─── Run steps (scoreboard) ───────────────────────────────────────────────────
export type StepStatusKey = "pending" | "running" | "waiting" | "completed" | "failed" | "skipped"

export const STEP_STATUS_META: Record<StepStatusKey, StatusMeta> = {
  pending: { label: "Pending", icon: Circle, chip: NEUTRAL, dot: "bg-slate-300", text: "text-muted-foreground/50" },
  running: { label: "Running", icon: Loader2, chip: BRAND, dot: "bg-primary", text: "text-primary", spin: true },
  waiting: { label: "Waiting", icon: Clock, chip: AMBER, dot: "bg-amber-400", text: "text-amber-500" },
  completed: { label: "Completed", icon: CheckCircle2, chip: GREEN, dot: "bg-emerald-500", text: "text-emerald-500" },
  failed: { label: "Failed", icon: XCircle, chip: RED, dot: "bg-red-500", text: "text-red-500" },
  skipped: { label: "Skipped", icon: CircleSlash, chip: NEUTRAL, dot: "bg-slate-300", text: "text-muted-foreground" },
}

// ─── Schedules (build session / configuration) ───────────────────────────────
export type ScheduleStatusKey = "active" | "paused" | "cancelled" | "completed"

export const SCHEDULE_STATUS_META: Record<ScheduleStatusKey, StatusMeta> = {
  active: { label: "Active", chip: "border-transparent bg-primary/12 text-primary", dot: "bg-primary", text: "text-primary" },
  paused: { label: "Paused", chip: "border-transparent bg-amber-500/10 text-amber-700", dot: "bg-amber-400", text: "text-amber-700" },
  cancelled: { label: "Cancelled", chip: "border-transparent bg-surface-container-high text-on-surface-variant", dot: "bg-slate-400", text: "text-on-surface-variant" },
  completed: { label: "Completed", chip: "border-transparent bg-surface-container-high text-on-surface-variant", dot: "bg-slate-400", text: "text-on-surface-variant" },
}

// ─── Team members ─────────────────────────────────────────────────────────────
export type MemberStatusKey = "active" | "suspended" | "invited"

export const MEMBER_STATUS_META: Record<MemberStatusKey, StatusMeta> = {
  active: { label: "Active", chip: GREEN, dot: "bg-emerald-500", text: "text-emerald-500" },
  suspended: { label: "Suspended", chip: NEUTRAL, dot: "bg-slate-400", text: "text-on-surface-variant" },
  invited: { label: "Invited", chip: AMBER, dot: "bg-amber-400", text: "text-amber-500" },
}

// ─── External connections ────────────────────────────────────────────────────
export type ConnectionCardStatusKey = "not_connected" | "connected" | "broken" | "coming_soon" | "not_required"

export const CONNECTION_STATUS_META: Record<ConnectionCardStatusKey, StatusMeta> = {
  not_connected: { label: "Not connected", icon: Circle, chip: NEUTRAL, dot: "bg-slate-400", text: "text-on-surface-variant" },
  connected: { label: "Connected", icon: CheckCircle2, chip: GREEN, dot: "bg-emerald-500", text: "text-emerald-500" },
  broken: { label: "Broken", icon: XCircle, chip: RED, dot: "bg-red-500", text: "text-red-500" },
  // Real in the catalog, no BE connect path yet — visible, never connectable.
  coming_soon: { label: "Coming soon", icon: Clock, chip: NEUTRAL, dot: "bg-slate-300", text: "text-on-surface-variant" },
  // Takes no credential at all (public APIs, webhook-delivered, pure utilities).
  // Meta exists so the Record stays exhaustive; connector cards deliberately
  // render NO chip for it — there is no state for the user to act on.
  not_required: { label: "No setup needed", icon: Circle, chip: NEUTRAL, dot: "bg-slate-300", text: "text-on-surface-variant" },
}

/** Normalize generic engine responses for connection cards. */
export function connectionCardStatus(status: string | null | undefined): ConnectionCardStatusKey {
  if (status === "connected") return "connected"
  if (status === "failed") return "broken"
  if (status === "coming_soon") return "coming_soon"
  if (status === "not_required") return "not_required"
  return "not_connected"
}

export type ConnectionOutcome = { tone: "success" | "warning" | "error"; message: string }

/**
 * What to tell the user after saving or testing a credential.
 *
 * Most Activepieces pieces publish no validate(), so the engine returns
 * `validated: false` — it stored the credential but never proved it works.
 * Reporting that as "connected" is the difference between a real check and a
 * green tick nobody earned, so unverified gets its own wording.
 */
export function connectionOutcome(
  status: { status: string; validated: boolean; reason?: string | null },
  connectorName: string,
): ConnectionOutcome {
  if (status.status === "failed") {
    return { tone: "error", message: status.reason ?? `${connectorName} rejected these credentials.` }
  }
  if (!status.validated) {
    return {
      tone: "warning",
      message: `${connectorName} saved, but we could not verify it — ${connectorName} offers no test. You will find out when a workflow runs.`,
    }
  }
  return { tone: "success", message: `${connectorName} connected and verified.` }
}

// ─── Product app rows ────────────────────────────────────────────────────────
/** A row's business state. Labels are what a user would say — never a machine
 *  status, which is the one thing app screens may not show. */
export type AppStateKey = "ok" | "attention" | "pending"

export const APP_STATE_META: Record<AppStateKey, StatusMeta> = {
  ok: { label: "On track", icon: CheckCircle2, chip: GREEN, dot: "bg-emerald-500", text: "text-emerald-500" },
  attention: { label: "Needs you", icon: Clock, chip: AMBER, dot: "bg-amber-400", text: "text-amber-500" },
  pending: { label: "Waiting", icon: Circle, chip: NEUTRAL, dot: "bg-slate-400", text: "text-on-surface-variant" },
}

// ─── Workflow badges ──────────────────────────────────────────────────────────
export type WorkflowBadgeKey = "draft" | "live" | "live_editing" | "paused" | "archived"

export const WORKFLOW_BADGE_META: Record<WorkflowBadgeKey, StatusMeta> = {
  live: { label: "Live", chip: "border-green-200 bg-green-50 text-green-700", dot: "bg-green-500", text: "text-green-700" },
  live_editing: { label: "Live · Editing", chip: "border-teal-200 bg-teal-50 text-teal-700", dot: "bg-teal-500", text: "text-teal-700" },
  draft: { label: "Draft", chip: "border-amber-200 bg-amber-50 text-amber-700", dot: "bg-amber-400", text: "text-amber-700" },
  paused: { label: "Paused", chip: "border-border bg-muted text-muted-foreground", dot: "bg-slate-400", text: "text-muted-foreground" },
  archived: { label: "Archived", chip: "border-border bg-muted text-muted-foreground", dot: "bg-slate-300", text: "text-muted-foreground" },
}
