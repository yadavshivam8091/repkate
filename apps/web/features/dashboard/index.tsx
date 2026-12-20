"use client"

import Link from "next/link"
import { useSession } from "next-auth/react"
import { useTranslations } from "next-intl"
import {
  Activity,
  CalendarDays,
  ChevronDown,
  CheckCircle2,
  CircleAlert,
  Clock3,
  FilePlus2,
  FileText,
  GitBranch,
  Plus,
  Rocket,
  XCircle,
  type LucideIcon,
} from "lucide-react"

import { useQuery } from "@tanstack/react-query"

import { useDashboard } from "@/features/dashboard/use-dashboard"
import { listWorkflows } from "@/lib/api/workflows"
import { useApps } from "@/lib/hooks/queries"
import { OnboardingScreen } from "@/features/onboarding"
import type {
  ActivityEvent,
  DashboardStat,
  ActivityType,
  Dashboard,
  GeneratedReport,
} from "@/lib/api/dashboard"
import { Button } from "@/components/ui/button"
import { PageHeading } from "@/components/ui/page-heading"
import { Card, CardContent } from "@/components/ui/card"
import { SectionCard } from "@/components/ui/section-card"
import { SkeletonCard } from "@/components/ui/skeleton-card"
import { AppsRow } from "./apps-row"
import { TemplatesRow } from "./templates-row"
import { AutomationsTable } from "./automations-table"
import { CreateMenuContent } from "@/components/layout/create-menu"
import { DropdownMenu, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { KpiCard } from "./kpi-card"
import { ActionRequiredCard } from "@/features/dashboard/operational-cards"
import { TONE_BG, TONE_TEXT, type Tone } from "@/lib/tone"
import { cn } from "@/lib/utils"

const ACTIVITY_META: Record<ActivityType, { icon: LucideIcon; tone: Tone }> = {
  deploy_success: { icon: Rocket, tone: "success" },
  run_success: { icon: CheckCircle2, tone: "brand" },
  run_running: { icon: Clock3, tone: "warning" },
  job_edited: { icon: GitBranch, tone: "warning" },
  draft_created: { icon: FilePlus2, tone: "neutral" },
  run_failed: { icon: XCircle, tone: "error" },
}


const EMPTY_DASHBOARD: Dashboard = {
  stats: [],
  actionItems: [],
  systemHealth: [],
  activity: [],
  recentlyGenerated: [],
  throughput: { total: "0", days: [] },
  topWorkflows: [],
  quickActions: [],
}

/**
 * No week-over-week delta to show — a brand-new account has no prior week, and
 * an empty slot reads as broken rather than as "nothing changed".
 *
 * The note is derived from the stat's OWN value, never assumed positive: green
 * "All good" under a 0% success rate would be a lie, and a dashboard that
 * flatters you is worse than one that says nothing. Each branch below only
 * claims good news when the number actually supports it.
 */
function fallbackNote(stat: DashboardStat): DashboardStat {
  if (stat.trend) return stat
  const count = Number.parseInt(stat.value, 10)
  const n = Number.isNaN(count) ? 0 : count

  switch (stat.id) {
    case "action":
      return n === 0
        ? { ...stat, trend: "All clear", trendTone: "positive" }
        : { ...stat, trend: "Needs review", trendTone: "warning" }
    case "success":
      // 0% also means "nothing finished yet" — the backend sends 0 when no run
      // has reached a terminal state, so it must not read as a failure.
      if (n === 0) return { ...stat, trend: "No completed runs yet", trendTone: "neutral" }
      if (n >= 90) return { ...stat, trend: "Healthy", trendTone: "positive" }
      return { ...stat, trend: "Below target", trendTone: "warning" }
    case "live":
      return n > 0
        ? { ...stat, trend: "All running", trendTone: "positive" }
        : { ...stat, trend: "Nothing live yet", trendTone: "neutral" }
    case "runs":
      return n > 0
        ? { ...stat, trend: "Active this week", trendTone: "positive" }
        : { ...stat, trend: "No runs yet", trendTone: "neutral" }
    default:
      return stat
  }
}

export function AnalyticsDashboard() {
  const { data, isLoading, isError, refetch } = useDashboard()
  const dashboard = normalizeDashboard(data)
  const showSkeletons = isLoading && !data
  const showUnavailable = isError || (!isLoading && !data)

  // Has this account built ANYTHING yet? `limit: 1` because the answer is
  // yes/no, and no `status` filter so a draft counts — someone mid-build has
  // started, and showing them a welcome screen would erase that.
  const { data: firstWorkflow, isLoading: probing } = useQuery({
    queryKey: ["workflows", "any"],
    queryFn: () => listWorkflows({ limit: 1 }),
    staleTime: 60_000,
  })
  const noWorkflowsYet = !probing && (firstWorkflow?.items.length ?? 0) === 0

  // Live apps replace Drafts in the KPI row. A draft count is a private
  // to-do; an app is the thing your team actually opens, so it earns the slot.
  //
  // Composed here rather than server-side because apps live in another service
  // and this exact query is ALREADY in flight for the cards below — same
  // queryKey, so react-query serves both from one request.
  const { data: appList } = useApps()
  const liveApps = (appList ?? []).filter((app) => app.status === "active")
  const needsSetup = liveApps.filter((app) => app.has_dormant_section).length
  const kpis: DashboardStat[] = dashboard.stats
    .filter((stat) => stat.id !== "drafts")
    .flatMap((stat) =>
      stat.id === "runs"
        ? [
            stat,
            {
              id: "apps" as const,
              value: String(liveApps.length),
              tone: "brand" as const,
              // Only says something when there IS something: a count of
              // healthy apps needs no trend line under it.
              trend:
                needsSetup > 0 ? `${needsSetup} need setup` : "All good",
              trendTone: needsSetup > 0 ? ("warning" as const) : ("positive" as const),
              urgent: false,
            },
          ]
        : [stat],
    )

  // Nothing built: the dashboard IS the onboarding. Rows of zeroes and empty
  // panels tell a new user nothing except that the product looks broken.
  if (noWorkflowsYet) return <OnboardingScreen />

  return (
    // No max-width cap: the 1520px one left symmetric dead space down both
    // sides on a wide screen, which the reference does not have — its content
    // runs to the padding. The sidebar already bounds how wide this can get.
    <div className="flex w-full flex-col gap-6 px-6 py-8 md:px-10">
      {showUnavailable ? <DashboardUnavailableBanner onRetry={() => void refetch()} /> : null}

      <DashboardGreeting />

      {/* ① KPI row — four cards, matching the reference. `stats` already
          carries trend + tone + urgent, so nothing here is invented. */}
      <section className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {showSkeletons
          ? Array.from({ length: 4 }).map((_, i) => <SkeletonCard key={i} variant="stat" />)
          : kpis.length > 0
            ? kpis
                  .slice(0, 4)
                  .map((stat, i) => (
                    <KpiCard
                      key={stat.id}
                      stat={fallbackNote(stat)}
                      className="dash-rise"
                      style={{ animationDelay: `${i * 60}ms` }}
                    />
                  ))
            : <DashboardEmptySummary />}
      </section>

      {/* ② Needs you — CONDITIONAL. A healthy account gets a calm dashboard
          rather than an empty amber box, same rule the app inbox follows. */}
      {!showSkeletons && dashboard.actionItems.length > 0 ? (
        <div className="dash-rise">
          <ActionRequiredCard items={dashboard.actionItems} />
        </div>
      ) : null}

      {/* ③ Apps before automations: the outcome before the machinery. */}
      <div className="dash-rise">
        <AppsRow />
      </div>

      {/* ④ Workflows and agents, one table. */}
      {showSkeletons ? (
        <SkeletonCard rows={5} />
      ) : (
        <div className="dash-rise">
          <AutomationsTable rows={dashboard.topWorkflows} />
        </div>
      )}

      {/* ⑤ The long tail: what happened, and what to start next. */}
      <section className="grid gap-4 xl:grid-cols-[minmax(0,1.4fr)_minmax(320px,1fr)]">
        {showSkeletons ? (
          <>
            <SkeletonCard rows={3} />
            <SkeletonCard rows={3} />
          </>
        ) : (
          <>
            <div className="dash-rise h-full [&>*]:h-full">
              <ActivityCard events={dashboard.activity} />
            </div>
            <div
              className="dash-rise h-full [&>*]:h-full"
              style={{ animationDelay: "60ms" }}
            >
              <RecentlyGeneratedCard reports={dashboard.recentlyGenerated} />
            </div>
          </>
        )}
      </section>

      <div className="dash-rise">
        <TemplatesRow />
      </div>

    </div>
  )
}

/** The reference's "Welcome Back, Jane!" band — greeting on the left, date and
 *  the primary action on the right. */
function DashboardGreeting() {
  const { data: session } = useSession()
  const firstName = (session?.user?.name || "").trim().split(/\s+/)[0]

  return (
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div>
        <PageHeading
          title={firstName ? `Welcome back, ${firstName}` : "Welcome back"}
          description="Here's what your automations did today."
        />
      </div>
      <div className="flex items-center gap-2">
        <span className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-card px-3 text-sm text-on-surface-variant ring-1 ring-outline-variant/70">
          <CalendarDays className="size-4" />
          {/* A fixed locale: `undefined` let the server (en-US) and the browser
              (en-GB) disagree and React logged a hydration mismatch on every
              dashboard load. */}
          {new Date().toLocaleDateString("en-IN", {
            day: "numeric",
            month: "long",
            year: "numeric",
          })}
        </span>
        {/* The SAME menu the sidebar's Create button opens — it was a bare
            link to "/", which is not what Create does anywhere else. */}
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button>
              <Plus />
              Create
              <ChevronDown className="opacity-60" />
            </Button>
          </DropdownMenuTrigger>
          <CreateMenuContent align="end" />
        </DropdownMenu>
      </div>
    </div>
  )
}

function normalizeDashboard(data: Dashboard | null | undefined): Dashboard {
  return {
    stats: Array.isArray(data?.stats) ? data.stats : EMPTY_DASHBOARD.stats,
    actionItems: Array.isArray(data?.actionItems) ? data.actionItems : EMPTY_DASHBOARD.actionItems,
    systemHealth: Array.isArray(data?.systemHealth) ? data.systemHealth : EMPTY_DASHBOARD.systemHealth,
    activity: Array.isArray(data?.activity) ? data.activity : EMPTY_DASHBOARD.activity,
    recentlyGenerated: Array.isArray(data?.recentlyGenerated)
      ? data.recentlyGenerated
      : EMPTY_DASHBOARD.recentlyGenerated,
    throughput: data?.throughput && Array.isArray(data.throughput.days)
      ? data.throughput
      : EMPTY_DASHBOARD.throughput,
    topWorkflows: Array.isArray(data?.topWorkflows) ? data.topWorkflows : EMPTY_DASHBOARD.topWorkflows,
    quickActions: Array.isArray(data?.quickActions) ? data.quickActions : EMPTY_DASHBOARD.quickActions,
  }
}

function DashboardUnavailableBanner({ onRetry }: { onRetry: () => void }) {
  return (
    <Card className="border-amber-500/25 bg-amber-500/5 ring-amber-500/20">
      <CardContent className="flex flex-col gap-3 py-4 sm:flex-row sm:items-center sm:justify-between">
        <div className="flex items-start gap-3">
          <span className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-full bg-amber-500/10 text-amber-700 dark:text-amber-300">
            <CircleAlert className="size-4" />
          </span>
          <div>
            <div className="text-sm font-semibold text-on-surface">Dashboard data is not available</div>
            <p className="mt-0.5 text-sm text-on-surface-variant">
              We could not load analytics right now. The rest of the workspace is still usable.
            </p>
          </div>
        </div>
        <Button type="button" variant="outline" onClick={onRetry} className="self-start sm:self-center">
          Retry
        </Button>
      </CardContent>
    </Card>
  )
}

function DashboardEmptySummary() {
  return (
    <Card className="sm:col-span-2 lg:col-span-3 xl:col-span-5">
      <CardContent className="flex min-h-28 items-center justify-center text-center">
        <div>
          <div className="text-sm font-semibold text-on-surface">No analytics yet</div>
          <p className="mt-1 text-sm text-on-surface-variant">
            Dashboard metrics will appear here once workflows and runs start reporting data.
          </p>
        </div>
      </CardContent>
    </Card>
  )
}


/* ---------------------------- Activity feed --------------------------- */

function ActivityCard({ events }: { events: ActivityEvent[] }) {
  const t = useTranslations("dashboard")
  const visible = events

  return (
    <SectionCard
      icon={Clock3}
      title={t("activity.title")}
    >
      {visible.length === 0 ? (
        <p className="py-6 text-center text-sm text-on-surface-variant">{t("activity.empty")}</p>
      ) : (
        <ol className="flex flex-col">
          {visible.map((event, i) => {
            const meta = ACTIVITY_META[event.type] ?? { icon: Activity, tone: "neutral" as const }
            const Icon = meta.icon
            const last = i === visible.length - 1
            return (
              <li key={event.id} className="relative flex gap-3.5 pb-5 last:pb-0">
                {/* connector line through the node centers */}
                {!last ? (
                  <span className="absolute top-8 bottom-0 left-4 w-px -translate-x-1/2 bg-outline-variant/50" />
                ) : null}
                <span
                  className={cn(
                    "relative z-10 flex size-8 shrink-0 items-center justify-center rounded-full",
                    TONE_BG[meta.tone],
                  )}
                >
                  <Icon className={cn("size-4", TONE_TEXT[meta.tone])} />
                </span>
                <div className="min-w-0 flex-1 pt-1">
                  <div className="flex flex-wrap items-center gap-x-2">
                    <span className="text-sm font-semibold text-on-surface">
                      {t(`activity.types.${event.type}`)}
                    </span>
                    <span className="text-xs text-on-surface-variant">· {event.time}</span>
                  </div>
                  <p className="mt-0.5 text-xs text-on-surface-variant">{event.detail}</p>
                </div>
              </li>
            )
          })}
        </ol>
      )}
      <Button
 asChild
        variant="outline"
        className="mt-4 w-full rounded-xl border-dashed text-on-surface-variant">
        <Link href="/runs">{t("activity.viewHistory")}</Link>
      </Button>
    </SectionCard>
  )
}

/* ------------------------- Recently Generated ------------------------- */

function RecentlyGeneratedCard({ reports }: { reports: GeneratedReport[] }) {
  const t = useTranslations("dashboard")
  return (
    <SectionCard
      icon={FileText}
      title={t("generated.title")}
      contentClassName="flex flex-col gap-2 pt-3"
      action={
        <Link
          href="/runs"
          className="text-xs font-medium text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline"
        >
          View all →
        </Link>
      }
    >
      {reports.length === 0 ? (
        <EmptyPanelMessage message="No reports have been generated yet." />
      ) : reports.map((report) => {
          const failed = report.status === "failed"
          return (
            <div
              key={report.id}
              className="flex items-start gap-3 rounded-xl border border-outline-variant/55 bg-surface-container-lowest px-4 py-3"
            >
              <div className="min-w-0 flex-1">
                <div className="text-sm font-semibold text-on-surface">{report.name}</div>
                <div className={cn("text-xs", failed ? "text-rose-600 dark:text-rose-400" : "text-on-surface-variant")}>
                  {failed
                    ? t("generated.failed", { time: report.time })
                    : t("generated.generated", { time: report.time })}
                </div>
                {report.error ? (
                  <div className="mt-0.5 text-xs font-medium text-rose-600 dark:text-rose-400">{report.error}</div>
                ) : null}
              </div>
              {failed ? (
                <CircleAlert className="mt-0.5 size-4 shrink-0 text-rose-600 dark:text-rose-400" />
              ) : (
                <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-emerald-600 dark:text-emerald-400" />
              )}
            </div>
          )
        })}
    </SectionCard>
  )
}




function EmptyPanelMessage({ className, message }: { className?: string; message: string }) {
  return (
    <div className={cn("flex min-h-24 items-center justify-center rounded-xl text-center text-sm text-on-surface-variant", className)}>
      {message}
    </div>
  )
}
