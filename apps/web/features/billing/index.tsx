"use client"

/**
 * Billing & Usage — three tabs, because these are three different questions:
 *
 *   Overview  "am I fine?"        balance, what expires, how long it lasts
 *   Usage     "where did it go?"  the burn chart and every execution
 *   Plans     "what am I on?"     the plan, the meters, the credit history
 *
 * Card treatment matches the settings screens (white frame, grey inset panel,
 * `rule-ticks` seams, glyph header) and the tab rail is the settings rail.
 *
 * Nothing here can change a balance — credits move through the usage queue or
 * through ops — so every control is a filter, a range or a link. The two
 * payment actions are disabled on purpose: no payment route exists yet, and a
 * dialog that cannot complete is worse than a labelled dead button.
 */

import { Fragment, useState } from "react"
import Link from "next/link"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  Check,
  ChevronDown,
  CreditCard,
  Receipt,
  ShieldAlert,
  TriangleAlert,
  Wallet,
  Zap,
} from "lucide-react"
import { toast } from "sonner"

import { PageError, PageLoading } from "@/components/ui/async-states"
import { PageHeading } from "@/components/ui/page-heading"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Skeleton } from "@/components/ui/skeleton"
import { CreditBurnChart } from "@/features/billing/credit-burn-chart"
import { useSettings } from "@/features/settings/use-settings"
import {
  CHART_CATEGORIES,
  beginPlanCheckout,
  getBillingOverview,
  getUsageSummary,
  listBillingPlans,
  listCreditTransactions,
  listUsage,
  setPlanCancellation,
  toChartCategory,
  type BillingOverview,
  type BillingPlan,
  type BillingSubscription,
  type CapabilitySpend,
  type CreditTransactionRow,
  type DailySpend,
  type SubjectType,
  type UsageRow,
  type UsageSummary,
} from "@/lib/api/billing"
import { formatDate, formatDateTime, shortId } from "@/lib/format"
import { cn } from "@/lib/utils"

/**
 * What each plan gives, as product COPY rather than as data.
 *
 * Keyed by the base plan code, and cumulative — "Everything in Starter, plus"
 * beats repeating four shared lines on four cards, which is how anyone actually
 * reads a plan grid.
 *
 * Deliberately not derived from `plan.entitlements_json`: those strings
 * (`seats:10`) are the machine-readable list for enforcement, and nothing reads
 * them yet. Rendering them raw gives lines like "seats 10". When gates land they
 * should be checked against the entitlement, and this table stays the wording.
 */
const PLAN_COPY: Record<
  string,
  { tagline: string; inherits?: string; points: string[]; popular?: boolean }
> = {
  free: {
    tagline: "Try every capability",
    points: [
      "3 workflows",
      "Unlimited connected apps",
      "1 seat",
      "1 run at a time",
      "Community support",
    ],
  },
  starter: {
    tagline: "One person, a few recurring jobs",
    inherits: "Free",
    points: [
      "Unlimited workflows",
      "3 seats",
      "2 runs at the same time",
      "Buy extra credits",
      "Email support",
    ],
  },
  growth: {
    tagline: "A team, every day",
    inherits: "Starter",
    popular: true,
    points: ["10 seats", "5 runs at the same time", "Chat support", "Priority queue"],
  },
  scale: {
    tagline: "High-volume automation",
    inherits: "Growth",
    points: [
      "Unlimited seats",
      "20 runs at the same time",
      "Dedicated success manager",
      "99.9% uptime SLA",
    ],
  },
}

/** The comparison, kept to what the product actually does today.
 *
 * Retention, audit log, schedule floors and SSO were here and are gone: history
 * is kept indefinitely for now, and a row that promises a limit nothing enforces
 * is a row that lies. They come back when the trimming does.
 *
 * "Unlimited" is spelled out rather than drawn as ∞ — the glyph is smaller than
 * the surrounding text, reads as a rendering artefact at 12px, and is not what a
 * screen reader says.
 */
const COMPARE: { group: string; rows: { label: string; values: string[] }[] }[] = [
  {
    group: "Usage",
    rows: [
      { label: "Credits per month", values: ["500", "5,000", "20,000", "75,000"] },
      { label: "Runs at the same time", values: ["1", "2", "5", "20"] },
      { label: "Buy extra credits", values: ["—", "✓", "✓", "✓"] },
    ],
  },
  {
    group: "Build",
    rows: [
      { label: "Workflows", values: ["3", "Unlimited", "Unlimited", "Unlimited"] },
      { label: "Connected apps", values: ["Unlimited", "Unlimited", "Unlimited", "Unlimited"] },
      { label: "Seats", values: ["1", "3", "10", "Unlimited"] },
    ],
  },
  {
    group: "Support",
    rows: [
      { label: "Community & docs", values: ["✓", "✓", "✓", "✓"] },
      { label: "Email", values: ["—", "✓", "✓", "✓"] },
      { label: "Chat", values: ["—", "—", "✓", "✓"] },
      { label: "Priority queue", values: ["—", "—", "✓", "✓"] },
    ],
  },
]

/** A six-step browser run: 1 admission + 6 × 8. The number that makes a credit
 *  count mean something to someone who has never counted a credit. */
const CREDITS_PER_RUN = 49

type TabId = "overview" | "usage" | "plans"

const TABS: { id: TabId; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "usage", label: "Usage" },
  { id: "plans", label: "Plans" },
]

const RANGES = [7, 30, 90] as const

/** The window the projection is computed from — long enough to survive one
 *  quiet weekend, short enough to still describe how the account is used now. */
const PROJECTION_DAYS = 30

export function BillingScreen() {
  const [tab, setTab] = useState<TabId>("overview")
  const overviewQuery = useQuery({ queryKey: ["billing", "overview"], queryFn: getBillingOverview })

  const overview = overviewQuery.data

  return (
    <div className="flex w-full flex-col gap-5 px-6 py-8 md:px-10">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <PageHeading
          title="Billing & Usage"
          description="Credits, what consumed them, and what happens when they run out."
        />
        {overview?.plan ? (
          <span className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-outline-variant bg-card px-3 text-sm text-on-surface-variant">
            <CreditCard className="size-4" />
            {overview.plan.name}
          </span>
        ) : null}
      </div>

      {/* Same rail as Settings: the grey is the track, the ACTIVE tab is the
          raised white pill. */}
      <div className="flex flex-wrap gap-1 rounded-xl bg-surface-container/70 p-1.5">
        {TABS.map((entry) => (
          <button
            key={entry.id}
            type="button"
            onClick={() => setTab(entry.id)}
            aria-pressed={tab === entry.id}
            className={cn(
              "flex h-8 items-center rounded-lg px-3 text-sm transition-colors",
              tab === entry.id
                ? "bg-card font-medium text-on-surface shadow-sm"
                : "text-on-surface-variant hover:text-on-surface",
            )}
          >
            {entry.label}
          </button>
        ))}
      </div>

      {overviewQuery.isLoading ? (
        <PageLoading className="py-20" />
      ) : overviewQuery.isError || !overview ? (
        <PageError
          message="Could not load billing."
          onRetry={() => void overviewQuery.refetch()}
          className="min-h-40"
        />
      ) : tab === "overview" ? (
        <OverviewTab overview={overview} />
      ) : tab === "usage" ? (
        <UsageTab overview={overview} />
      ) : (
        <PlansTab overview={overview} />
      )}
    </div>
  )
}

/* ─────────────────────────────── shells ─────────────────────────────── */

function BillingCard({
  icon: Icon,
  title,
  description,
  action,
  className,
  bodyClassName,
  children,
}: {
  icon: typeof Wallet
  title: string
  description?: string
  action?: React.ReactNode
  className?: string
  bodyClassName?: string
  children: React.ReactNode
}) {
  return (
    <div
      className={cn(
        "card-raised flex flex-col rounded-xl border border-outline-variant bg-card p-2.5",
        className,
      )}
    >
      <div className="flex flex-wrap items-start justify-between gap-3 px-3.5 pb-3 pt-2.5">
        <div className="flex flex-col gap-1">
          <div className="flex items-center gap-2.5">
            <span className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary text-primary-foreground">
              <Icon className="size-4" />
            </span>
            <h2 className="ui-panel-title">{title}</h2>
          </div>
          {description ? (
            <p className="text-body-sm text-on-surface-variant">{description}</p>
          ) : null}
        </div>
        {action}
      </div>
      <div className={cn("flex-1 rounded-lg bg-surface-container px-4 py-4", bodyClassName)}>
        {children}
      </div>
    </div>
  )
}

function Group({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-col gap-2">
        <span className="rule-ticks w-full" aria-hidden />
        <span className="ui-label uppercase tracking-wide">{label}</span>
      </div>
      {children}
    </section>
  )
}

function Tile({
  label,
  value,
  hint,
  tone = "neutral",
}: {
  label: string
  value: string
  hint?: string
  tone?: "neutral" | "negative"
}) {
  return (
    <div className="card-raised flex flex-col rounded-xl border border-outline-variant bg-card p-2.5">
      <div className="flex flex-col gap-1 rounded-lg bg-surface-container px-3.5 py-3">
        <span className="ui-label truncate">{label}</span>
        <span
          className={cn(
            "text-metric tabular-nums",
            tone === "negative" ? "text-error" : "text-on-surface",
          )}
        >
          {value}
        </span>
        <span className="text-xs text-on-surface-variant">{hint ?? " "}</span>
      </div>
    </div>
  )
}

function MetaPair({ label, value }: { label: string; value: string }) {
  return (
    <span className="flex min-w-0 flex-col gap-0.5">
      <span className="ui-label">{label}</span>
      <span className="truncate text-xs text-on-surface first-letter:uppercase">{value}</span>
    </span>
  )
}

/** Blocked and low-balance both say what did NOT happen — "no credits" alone
 *  gets a support ticket asking why the schedule stopped. */
function BalanceBanners({ overview }: { overview: BillingOverview }) {
  const account = overview.account
  const blocked = !!account.blocked_at
  const low = !blocked && account.balance <= account.low_balance_threshold

  if (blocked) {
    return (
      <div className="flex flex-wrap items-start gap-3 rounded-xl border border-destructive/30 bg-destructive/5 px-4 py-3">
        <TriangleAlert className="mt-0.5 size-4 shrink-0 text-destructive" />
        <div className="min-w-0 flex-1">
          <p className="text-sm font-semibold text-on-surface">No credits left</p>
          <p className="text-sm text-on-surface-variant">
            New runs are refused and scheduled triggers are not firing. Nothing was deleted or
            disabled — everything resumes as soon as credits arrive.
            {account.blocked_at ? ` Paused since ${formatDateTime(account.blocked_at)}.` : ""}
          </p>
        </div>
      </div>
    )
  }
  if (low) {
    return (
      <div className="flex flex-wrap items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-3">
        <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-600 dark:text-amber-500" />
        <p className="min-w-0 flex-1 text-sm text-on-surface">
          {formatCredits(account.balance)} credits left. Runs still start, but they stop when the
          balance reaches {formatCredits(account.block_below)}.
        </p>
      </div>
    )
  }
  return null
}

/* ─────────────────────────────── Overview ─────────────────────────────── */

function OverviewTab({ overview }: { overview: BillingOverview }) {
  const summaryQuery = useQuery({
    queryKey: ["billing", "usage-summary", PROJECTION_DAYS],
    queryFn: () => getUsageSummary(PROJECTION_DAYS),
  })

  const { account } = overview
  const summary = summaryQuery.data
  const total = account.balance_granted + account.balance_purchased
  const grantedShare = total > 0 ? (account.balance_granted / total) * 100 : 0

  return (
    <div className="flex flex-col gap-5">
      <BalanceBanners overview={overview} />

      <div className="grid gap-4 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)]">
        <BillingCard
          icon={Wallet}
          title="Credit balance"
          description="Everything the account can spend right now."
        >
          <div className="flex flex-col gap-6">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div className="flex flex-col gap-0.5">
                <span
                  className={cn(
                    "text-metric tabular-nums",
                    account.balance < 0 ? "text-error" : "text-on-surface",
                  )}
                >
                  {formatCredits(account.balance)}
                </span>
                <span className="text-xs text-on-surface-variant">credits available</span>
              </div>
              {/* Expiring is a SECOND number, never folded into the balance —
                  they behave differently at the period boundary. */}
              <div className="flex flex-col gap-0.5 sm:items-end">
                <span className="text-title-lg tabular-nums text-on-surface">
                  {formatCredits(overview.credits_expiring ?? 0)}
                </span>
                <span className="text-xs text-on-surface-variant">
                  {overview.credits_expiring_at
                    ? `expires ${formatDate(overview.credits_expiring_at)}`
                    : "no expiring credits"}
                </span>
              </div>
            </div>

            <div className="flex flex-col gap-2">
              <span className="flex h-2.5 overflow-hidden rounded-[2px] bg-surface-container-highest">
                <span
                  className="h-full"
                  style={{ width: `${grantedShare}%`, background: "var(--credit-browser)" }}
                />
                <span className="h-full flex-1" style={{ background: "var(--credit-connector)" }} />
              </span>
              <div className="flex flex-wrap gap-x-5 gap-y-1 text-xs">
                <LegendDot token="var(--credit-browser)">
                  {formatCredits(account.balance_granted)} from the plan
                </LegendDot>
                <LegendDot token="var(--credit-connector)">
                  {formatCredits(account.balance_purchased)} purchased · never expires
                </LegendDot>
              </div>
            </div>

            <Group label={`Burn · last ${PROJECTION_DAYS} days`}>
              {summaryQuery.isLoading ? (
                <Skeleton className="h-16 rounded-lg" />
              ) : (
                <div className="flex flex-wrap items-end justify-between gap-4">
                  <Sparkline daily={(summary?.daily ?? []).slice(-14)} />
                  <Projection balance={account.balance} summary={summary} />
                </div>
              )}
            </Group>
          </div>
        </BillingCard>

        <BillingCard
          icon={ShieldAlert}
          title="Limits"
          description="When credits stop new work."
        >
          <div className="flex flex-col gap-6">
            <Group label="Thresholds">
              <div className="flex flex-col gap-3">
                <LimitRow
                  label="Warn below"
                  value={formatCredits(account.low_balance_threshold)}
                  hint="The low-balance banner appears."
                />
                <LimitRow
                  label="Stop below"
                  value={formatCredits(account.block_below)}
                  hint="New runs are refused; triggers stop firing."
                />
              </div>
            </Group>
            <Group label="What never stops">
              <p className="text-sm text-on-surface-variant">
                A run already underway always finishes, even if that takes the balance negative.
                Nothing is deleted or disabled — work resumes the moment credits arrive.
              </p>
            </Group>
          </div>
        </BillingCard>
      </div>
    </div>
  )
}

function LegendDot({ token, children }: { token: string; children: React.ReactNode }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className="size-2 shrink-0 rounded-[2px]" style={{ background: token }} aria-hidden />
      <span className="text-on-surface-variant">{children}</span>
    </span>
  )
}

function LimitRow({ label, value, hint }: { label: string; value: string; hint: string }) {
  return (
    <div className="flex items-start justify-between gap-3 rounded-lg border border-outline-variant bg-card px-3.5 py-2.5">
      <span className="flex min-w-0 flex-col gap-0.5">
        <span className="text-sm text-on-surface">{label}</span>
        <span className="text-xs text-on-surface-variant">{hint}</span>
      </span>
      <span className="shrink-0 text-sm tabular-nums text-on-surface">{value}</span>
    </div>
  )
}

/** One series, one hue, no legend — the group label names it. Columns, not a
 *  line: the days are discrete buckets. */
function Sparkline({ daily }: { daily: DailySpend[] }) {
  if (daily.length === 0) {
    return <p className="text-sm text-on-surface-variant">Nothing spent yet.</p>
  }
  const peak = Math.max(...daily.map((row) => Number(row.total)), 1)
  return (
    <div className="flex h-12 items-end gap-[3px]">
      {daily.map((row) => (
        <span
          key={row.day}
          title={`${formatDate(row.day)} · ${formatCredits(Number(row.total))} credits`}
          className="w-2 rounded-[2px] bg-primary/70"
          style={{ height: `${Math.max((Number(row.total) / peak) * 100, 4)}%` }}
        />
      ))}
    </div>
  )
}

/** "Lasts to <date>" beats "X per day": the question is when, not the rate.
 *  Computed here rather than server-side — it is arithmetic on two numbers the
 *  client already holds. */
function Projection({
  balance,
  summary,
}: {
  balance: number
  summary: UsageSummary | undefined
}) {
  const spent = Number(summary?.total_credits ?? 0)
  const perDay = spent / PROJECTION_DAYS

  if (perDay <= 0) {
    return (
      <p className="max-w-[16rem] text-xs text-on-surface-variant">
        Not enough usage yet to project how long the balance lasts.
      </p>
    )
  }
  if (balance <= 0) {
    return (
      <p className="max-w-[16rem] text-xs text-on-surface-variant">
        {formatCredits(perDay)} credits/day recently. The balance is already spent.
      </p>
    )
  }

  const daysLeft = balance / perDay
  const runsOut = new Date(Date.now() + daysLeft * 86_400_000)
  return (
    <p className="max-w-[18rem] text-xs text-on-surface-variant">
      <span className="text-on-surface">
        Lasts to {formatDate(runsOut.toISOString())}
      </span>{" "}
      at {formatCredits(perDay)} credits/day — about {Math.floor(daysLeft)} days.
    </p>
  )
}

/* ─────────────────────────────── Usage ─────────────────────────────── */

function UsageTab({ overview }: { overview: BillingOverview }) {
  const [days, setDays] = useState<number>(30)
  const summaryQuery = useQuery({
    queryKey: ["billing", "usage-summary", days],
    queryFn: () => getUsageSummary(days),
  })
  const usageQuery = useQuery({ queryKey: ["billing", "usage"], queryFn: () => listUsage(20) })

  const account = overview.account

  return (
    <div className="flex flex-col gap-5">
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        <Tile
          label={`Used · last ${days}d`}
          value={formatCredits(summaryQuery.data?.total_credits ?? 0)}
          hint="credits"
        />
        <Tile
          label="Executions"
          value={formatCredits(
            (summaryQuery.data?.by_capability ?? []).reduce((sum, row) => sum + row.executions, 0),
          )}
          hint="including free ones"
        />
        <Tile
          label="Balance"
          value={formatCredits(account.balance)}
          hint="credits"
          tone={account.balance < 0 ? "negative" : "neutral"}
        />
        <Tile
          label="Purchased"
          value={formatCredits(account.balance_purchased)}
          hint="never expires"
        />
      </div>

      <BillingCard
        icon={Zap}
        title="Credit burn"
        description="What consumed credits, day by day."
        action={
          <div className="flex gap-1 rounded-lg bg-surface-container/70 p-1">
            {RANGES.map((range) => (
              <button
                key={range}
                type="button"
                onClick={() => setDays(range)}
                aria-pressed={days === range}
                className={cn(
                  "flex h-7 items-center rounded-md px-2.5 text-xs transition-colors",
                  days === range
                    ? "bg-card font-medium text-on-surface shadow-sm"
                    : "text-on-surface-variant hover:text-on-surface",
                )}
              >
                {range}d
              </button>
            ))}
          </div>
        }
      >
        {summaryQuery.isLoading ? (
          <Skeleton className="h-48 rounded-lg" />
        ) : summaryQuery.isError ? (
          <p className="py-10 text-center text-sm text-on-surface-variant">
            Could not load the summary.
          </p>
        ) : (
          <div className="flex flex-col gap-6">
            <CreditBurnChart daily={summaryQuery.data?.daily ?? []} />
            <Group label="Where it went">
              <CapabilityBreakdown rows={summaryQuery.data?.by_capability ?? []} />
            </Group>
          </div>
        )}
      </BillingCard>

      <BillingCard
        icon={Receipt}
        title="Executions"
        description="Every unit of work recorded, including the free ones."
      >
        {usageQuery.isLoading ? (
          <Skeleton className="h-40 rounded-lg" />
        ) : (usageQuery.data ?? []).length === 0 ? (
          <p className="py-8 text-center text-sm text-on-surface-variant">Nothing recorded yet.</p>
        ) : (
          <ul className="divide-y divide-outline-variant/50 overflow-hidden rounded-xl border border-outline-variant bg-card">
            {(usageQuery.data ?? []).map((row) => (
              <UsageRowItem key={row.id} row={row} />
            ))}
          </ul>
        )}
      </BillingCard>
    </div>
  )
}

function CapabilityBreakdown({ rows }: { rows: CapabilitySpend[] }) {
  const paid = rows.filter((row) => row.credits > 0)
  if (paid.length === 0) {
    return <p className="text-sm text-on-surface-variant">Nothing has cost credits yet.</p>
  }
  const peak = Math.max(...paid.map((row) => row.credits))
  const total = paid.reduce((sum, row) => sum + row.credits, 0)

  return (
    <div className="flex flex-col gap-2">
      {paid.slice(0, 8).map((row) => {
        const category = CHART_CATEGORIES.find((c) => c.key === toChartCategory(row.category))
        return (
          <div key={row.capability_ref} className="flex items-center gap-3">
            <span
              className="w-40 shrink-0 truncate text-xs text-on-surface"
              title={row.capability_ref}
            >
              {capabilityLabel(row.capability_ref)}
            </span>
            <span className="h-2.5 min-w-0 flex-1 overflow-hidden rounded-[2px] bg-surface-container-highest">
              <span
                className="block h-full rounded-[2px]"
                style={{
                  width: `${Math.max((row.credits / peak) * 100, 1)}%`,
                  background: category?.token,
                }}
              />
            </span>
            <span className="w-14 shrink-0 text-right text-xs tabular-nums text-on-surface-variant">
              {row.executions}×
            </span>
            <span className="w-12 shrink-0 text-right text-xs tabular-nums text-on-surface">
              {formatCredits(row.credits)}
            </span>
            <span className="w-10 shrink-0 text-right text-xs tabular-nums text-on-surface-variant">
              {Math.round((row.credits / total) * 100)}%
            </span>
          </div>
        )
      })}
    </div>
  )
}

function UsageRowItem({ row }: { row: UsageRow }) {
  const free = row.credits === 0
  return (
    <li className="flex items-center gap-3 px-4 py-2.5">
      <span className="w-28 shrink-0 text-xs tabular-nums text-on-surface-variant">
        {formatDateTime(row.created_at)}
      </span>
      <span className="w-32 shrink-0 truncate text-xs text-on-surface-variant">
        {subjectLabel(row.subject_type, row.subject_id)}
      </span>
      <span className="min-w-0 flex-1 truncate text-sm text-on-surface">
        {capabilityLabel(row.capability_ref)}
      </span>
      <span className="w-16 shrink-0 text-right text-xs tabular-nums text-on-surface-variant">
        {row.unit_credits === null ? "" : `@ ${formatCredits(row.unit_credits)}`}
      </span>
      <span
        className={cn(
          "w-16 shrink-0 text-right text-sm tabular-nums",
          free ? "text-on-surface-variant" : "text-on-surface",
        )}
      >
        {free ? "free" : formatCredits(row.credits)}
      </span>
    </li>
  )
}

/* ─────────────────────────────── Plans ─────────────────────────────── */

function PlansTab({ overview }: { overview: BillingOverview }) {
  const plansQuery = useQuery({ queryKey: ["billing", "plans"], queryFn: listBillingPlans })
  const txnQuery = useQuery({
    queryKey: ["billing", "transactions"],
    queryFn: () => listCreditTransactions(20),
  })
  const settingsQuery = useSettings()

  const [upgradeOpen, setUpgradeOpen] = useState(false)

  const { plan, subscription } = overview

  return (
    <div className="flex flex-col gap-4">
      {/* Current plan: name and what it is on the left, price on the right. */}
      <BillingCard
        icon={CreditCard}
        title="Current plan"
        action={
          <div className="flex gap-2">
            <CancelPlanButton plan={plan} subscription={subscription} />
            <Button onClick={() => setUpgradeOpen(true)}>Upgrade plan</Button>
          </div>
        }
      >
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 flex-col gap-0.5">
            <span className="text-title-lg text-on-surface">{plan ? plan.name : "No plan"}</span>
            <span className="text-sm text-on-surface-variant">
              {plan
                ? plan.description ||
                  `${formatCredits(plan.credits_included)} credits granted ${plan.credit_grant_period}`
                : "This account has no subscription — purchased credits still work."}
            </span>
          </div>
          {plan ? (
            <div className="flex items-baseline gap-1">
              <span className="text-metric tabular-nums text-on-surface">
                {formatPrice(plan.price_amount, plan.currency)}
              </span>
              <span className="text-sm text-on-surface-variant">
                /{plan.billing_period === "annual" ? "year" : "month"}
              </span>
            </div>
          ) : null}
        </div>

        {subscription ? (
          <div className="mt-5 flex flex-col gap-3">
            <span className="rule-ticks w-full" aria-hidden />
            <div className="flex flex-wrap gap-x-10 gap-y-3">
              <MetaPair label="Status" value={subscription.status} />
              <MetaPair label="Credits renew" value={formatDate(subscription.credit_period_end)} />
              <MetaPair label="Term ends" value={formatDate(subscription.period_end)} />
              <MetaPair
                label="Cancels at period end"
                value={subscription.cancel_at_period_end ? "yes" : "no"}
              />
            </div>
          </div>
        ) : null}
      </BillingCard>

      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,340px)_minmax(0,1fr)]">
        <div className="flex flex-col gap-4">
          <BillingCard icon={Wallet} title="Payment method">
            {/* Card data lives with the payment provider, never here — RBI's
                card-on-file rules and PCI scope both point the same way. Until
                a provider is wired, an honest empty state. */}
            <div className="flex flex-col gap-3">
              <p className="text-sm text-on-surface-variant">
                No payment method on file. Cards and UPI mandates are held by the payment provider —
                Repkate never stores them.
              </p>
              <Button variant="outline" disabled title="Payments are not available yet">
                Add payment method
              </Button>
            </div>
          </BillingCard>

          <BillingCard
            icon={Receipt}
            title="Billing information"
            action={
              <Link
                href="/settings"
                className="text-sm text-on-surface-variant underline-offset-4 hover:text-on-surface hover:underline"
              >
                Edit info
              </Link>
            }
          >
            <div className="flex flex-col gap-3">
              <InfoPair label="Company" value={settingsQuery.data?.business.name} />
              <InfoPair label="GST number" value={settingsQuery.data?.business.gstNumber} />
              <InfoPair label="State" value={settingsQuery.data?.business.state} />
            </div>
          </BillingCard>
        </div>

        {/* Where an invoice history would sit. There are no invoices yet, and
            the ledger is the thing a customer actually needs to reconcile: every
            movement in and out of the balance. */}
        <BillingCard
          icon={Wallet}
          title="Credit history"
          description="Why the balance is what it is."
          bodyClassName="px-2.5 py-2.5"
        >
          {txnQuery.isLoading ? (
            <Skeleton className="h-64 rounded-lg" />
          ) : (txnQuery.data ?? []).length === 0 ? (
            <p className="py-16 text-center text-sm text-on-surface-variant">No movements yet.</p>
          ) : (
            <div className="overflow-x-auto rounded-lg border border-outline-variant bg-card">
              <table className="w-full min-w-[560px] border-collapse">
                <thead>
                  <tr className="border-b border-outline-variant">
                    <Th className="w-40">Date</Th>
                    <Th>Reason</Th>
                    <Th className="w-24">Bucket</Th>
                    <Th className="w-28 text-right">Credits</Th>
                  </tr>
                </thead>
                <tbody>
                  {(txnQuery.data ?? []).map((row) => (
                    <TransactionRowItem key={row.id} row={row} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </BillingCard>
      </div>

      <UpgradePlanDialog
        open={upgradeOpen}
        onOpenChange={setUpgradeOpen}
        plans={plansQuery.data}
        loading={plansQuery.isLoading}
        currentPlan={plan}
      />
    </div>
  )
}

/** One plan, both its periods. Annual is not a fourth column next to the three
 *  monthly ones — it is the same ladder on a different billing period, which is
 *  why it belongs behind a toggle rather than in the grid. */
type PlanGroup = {
  base: string
  monthly?: BillingPlan
  annual?: BillingPlan
  sortOrder: number
}

function groupPlans(plans: BillingPlan[]): PlanGroup[] {
  const groups = new Map<string, PlanGroup>()
  for (const plan of plans) {
    const base = plan.code.replace(/_annual$/, "")
    const group = groups.get(base) ?? { base, sortOrder: plan.sort_order }
    if (plan.billing_period === "annual") group.annual = plan
    else group.monthly = plan
    group.sortOrder = Math.min(group.sortOrder, plan.sort_order)
    groups.set(base, group)
  }
  return [...groups.values()].sort((a, b) => a.sortOrder - b.sortOrder)
}

function UpgradePlanDialog({
  open,
  onOpenChange,
  plans,
  loading,
  currentPlan,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  plans: BillingPlan[] | undefined
  loading: boolean
  currentPlan: BillingPlan | null
}) {
  const groups = groupPlans(plans ?? [])
  // Open on the period the account is actually on, so someone on annual is not
  // shown monthly prices for their own plan.
  const [period, setPeriod] = useState<"monthly" | "annual">(
    currentPlan?.billing_period === "annual" ? "annual" : "monthly",
  )
  const [compareOpen, setCompareOpen] = useState(false)
  const [busyCode, setBusyCode] = useState<string | null>(null)

  // Every paid tier discounts by the same ratio, so the first pair that has both
  // answers "how much does annual save".
  const pair = groups.find((group) => group.monthly && group.annual)
  const savings =
    pair?.monthly && pair.annual && pair.monthly.price_amount > 0
      ? Math.round((1 - pair.annual.price_amount / (pair.monthly.price_amount * 12)) * 100)
      : null

  const shownFor = (group: PlanGroup) =>
    // Free has no annual row and needs none — ₹0 either way.
    period === "annual" ? (group.annual ?? group.monthly) : (group.monthly ?? group.annual)

  async function choose(plan: BillingPlan) {
    setBusyCode(plan.code)
    try {
      // Leaves for the provider's hosted page. There is no in-app confirm step:
      // the card IS the choice, and a second "are you sure" before a checkout
      // the provider will itself confirm is a step that only loses people.
      await beginPlanCheckout(plan.code)
    } catch {
      toast.error("Payments are not connected yet", {
        description: "Plan changes are handled by our team for now — write to support.",
      })
    } finally {
      setBusyCode(null)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[calc(100vh-4rem)] overflow-y-auto sm:max-w-6xl">
        <DialogHeader>
          <DialogTitle>Choose a plan</DialogTitle>
          <DialogDescription>
            Credits arrive monthly on every plan. Prices exclude 18% GST.
          </DialogDescription>
        </DialogHeader>

        {pair ? (
          <div className="flex items-center gap-2">
            {/* A segmented control, not two loose pills: one bordered unit split
                by a hairline, so the two options read as one either/or choice. */}
            <div
              role="group"
              className="inline-flex h-8 overflow-hidden rounded-lg border border-outline-variant bg-card"
            >
              {(["monthly", "annual"] as const).map((option, index) => (
                <button
                  key={option}
                  type="button"
                  onClick={() => setPeriod(option)}
                  aria-pressed={period === option}
                  className={cn(
                    "flex h-full items-center px-3.5 text-xs capitalize transition-colors",
                    index > 0 && "border-l border-outline-variant",
                    period === option
                      ? "bg-primary font-medium text-primary-foreground"
                      : "text-on-surface-variant hover:bg-surface-container hover:text-on-surface",
                  )}
                >
                  {option}
                </button>
              ))}
            </div>
            {savings && savings > 0 ? (
              <span className="rounded-full bg-success/10 px-2 py-0.5 text-[10px] font-medium text-success">
                Save {savings}% yearly
              </span>
            ) : null}
          </div>
        ) : null}

        {loading ? (
          <Skeleton className="h-96 rounded-lg" />
        ) : groups.length === 0 ? (
          <p className="py-8 text-center text-sm text-on-surface-variant">
            No plans are published yet.
          </p>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {groups.map((group) => {
              const shown = shownFor(group)
              if (!shown) return null
              return (
                <PlanCard
                  key={group.base}
                  plan={shown}
                  base={group.base}
                  current={shown.id === currentPlan?.id}
                  busy={busyCode === shown.code}
                  onChoose={() => void choose(shown)}
                />
              )
            })}
          </div>
        )}

        {groups.length > 0 ? (
          <div className="flex flex-col gap-3">
            <button
              type="button"
              onClick={() => setCompareOpen((value) => !value)}
              aria-expanded={compareOpen}
              className="flex w-fit items-center gap-1.5 text-sm text-on-surface-variant transition-colors hover:text-on-surface"
            >
              <ChevronDown
                className={cn("size-4 transition-transform", compareOpen && "rotate-180")}
              />
              Compare all features
            </button>
            {compareOpen ? <CompareTable groups={groups} /> : null}
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  )
}

function CompareTable({ groups }: { groups: PlanGroup[] }) {
  const names = groups.map(
    (group) => PLAN_LABEL[group.base] ?? group.base.replace(/^./, (c) => c.toUpperCase()),
  )
  return (
    <div className="overflow-x-auto rounded-xl border border-outline-variant bg-card">
      <table className="w-full min-w-[640px] border-collapse text-sm">
        <thead>
          <tr className="border-b border-outline-variant">
            <Th>Feature</Th>
            {names.map((name) => (
              <Th key={name} className="text-center">
                {name}
              </Th>
            ))}
          </tr>
        </thead>
        <tbody>
          {COMPARE.map((section) => (
            <Fragment key={section.group}>
              <tr className="bg-surface-container/60">
                <td colSpan={names.length + 1} className="ui-label px-3.5 py-1.5 uppercase">
                  {section.group}
                </td>
              </tr>
              {section.rows.map((row) => (
                <tr key={row.label} className="border-b border-outline-variant/50 last:border-b-0">
                  <td className="px-3.5 py-2 text-on-surface-variant">{row.label}</td>
                  {row.values.slice(0, names.length).map((value, index) => (
                    <td
                      key={`${row.label}-${index}`}
                      className="px-3.5 py-2 text-center tabular-nums text-on-surface"
                    >
                      {value}
                    </td>
                  ))}
                </tr>
              ))}
            </Fragment>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/**
 * Cancel, or take a cancellation back.
 *
 * Only the entitlement side lives here. The recurring mandate is the payment
 * provider's, so once one is wired this same click must cancel there first — the
 * flag alone would end the plan while the debit carried on.
 *
 * Nothing to cancel on the free plan, so nothing is rendered: a disabled button
 * with a tooltip explaining why is noise where no action exists.
 */
function CancelPlanButton({
  plan,
  subscription,
}: {
  plan: BillingPlan | null
  subscription: BillingSubscription | null
}) {
  const [open, setOpen] = useState(false)
  const queryClient = useQueryClient()
  const canceling = subscription?.cancel_at_period_end ?? false

  const mutation = useMutation({
    mutationFn: () => setPlanCancellation(!canceling),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["billing", "overview"] })
      toast.success(
        canceling ? "Plan resumed" : "Plan will not renew",
        canceling
          ? undefined
          : {
              description: subscription
                ? `Everything keeps working until ${formatDate(subscription.period_end)}.`
                : undefined,
            },
      )
      setOpen(false)
    },
    onError: () =>
      toast.error("Could not change the plan", {
        description: "Nothing was cancelled. Try again, or write to support.",
      }),
  })

  if (!plan || plan.price_amount <= 0) return null

  if (canceling) {
    return (
      <Button variant="outline" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
        Resume plan
      </Button>
    )
  }

  return (
    <>
      <Button variant="outline" onClick={() => setOpen(true)}>
        Cancel plan
      </Button>
      <AlertDialog open={open} onOpenChange={setOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Stop {plan.name} renewing?</AlertDialogTitle>
            {/* Says what does NOT happen. Most cancellation anxiety is about
                losing work, not about losing the plan. */}
            <AlertDialogDescription asChild>
              <div className="flex flex-col gap-2">
                <span>
                  {subscription
                    ? `Everything keeps working until ${formatDate(subscription.period_end)}.`
                    : "Everything keeps working until the end of the paid term."}{" "}
                  After that the account moves to the Free plan.
                </span>
                <span>
                  Your workflows, apps and run history are not deleted. Credits you bought never
                  expire and stay on the account; the plan&apos;s monthly allowance ends with the
                  plan.
                </span>
              </div>
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Keep plan</AlertDialogCancel>
            <AlertDialogAction
              disabled={mutation.isPending}
              onClick={(event) => {
                // The dialog closes on success, not on click — a failed cancel
                // must not look like it worked.
                event.preventDefault()
                mutation.mutate()
              }}
            >
              {mutation.isPending ? "Cancelling…" : "Cancel plan"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}

function PlanCard({
  plan,
  base,
  current,
  busy,
  onChoose,
}: {
  plan: BillingPlan
  base: string
  current: boolean
  busy: boolean
  onChoose: () => void
}) {
  const annual = plan.billing_period === "annual"
  const copy = PLAN_COPY[base]
  const free = plan.price_amount <= 0

  return (
    <div
      className={cn(
        "flex flex-col rounded-xl border bg-card p-4 transition-colors",
        copy?.popular ? "border-primary ring-2 ring-primary/25" : "border-outline-variant",
        // The card someone is pointing at says so. Not on the plan they are
        // already on — there is nothing to choose there.
        !current && "hover:border-primary",
      )}
    >
      {/* One highlighted card is the anchor the others are judged against. */}
      {copy?.popular ? (
        <span className="mb-2.5 w-fit rounded-full bg-primary px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-primary-foreground">
          Most popular
        </span>
      ) : current ? (
        <span className="mb-2.5 w-fit rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-primary">
          Current
        </span>
      ) : (
        <span className="mb-2.5 h-[18px]" aria-hidden />
      )}

      <span className="text-title-lg text-on-surface">
        {/* The period toggle already says which period this is. */}
        {plan.name.replace(/\s*\(annual\)$/i, "")}
      </span>
      <span className="text-xs text-on-surface-variant">{copy?.tagline ?? plan.description}</span>

      <div className="mt-4 flex flex-col gap-0.5">
        <div className="flex items-baseline gap-1">
          {/* Annual is quoted per MONTH so the ladder stays comparable, with the
              amount actually charged spelled out underneath. */}
          <span className="text-metric tabular-nums text-on-surface">
            {formatPrice(
              annual ? Math.round(plan.price_amount / 12) : plan.price_amount,
              plan.currency,
            )}
          </span>
          <span className="text-xs text-on-surface-variant">{free ? "forever" : "/month"}</span>
        </div>
        <span className="text-xs text-on-surface-variant">
          {annual
            ? `${formatPrice(plan.price_amount, plan.currency)} billed yearly · + GST`
            : free
              ? "No card needed"
              : "+ 18% GST"}
        </span>
      </div>

      <div className="mt-3 flex flex-col gap-0.5">
        <span className="text-sm text-on-surface">
          {formatCredits(plan.credits_included)} credits every month
        </span>
        <span className="text-xs text-on-surface-variant">
          ≈ {approxRuns(plan.credits_included)} browser runs
        </span>
      </div>

      <Button
        className="mt-4 w-full"
        variant={copy?.popular ? "default" : "outline"}
        disabled={current || busy}
        onClick={onChoose}
      >
        {current ? "Your plan" : busy ? "Opening…" : `Choose ${plan.name.split(" ")[0]}`}
      </Button>

      <span className="rule-ticks mt-4 w-full" aria-hidden />

      <span className="mt-3 text-xs text-on-surface-variant">
        {copy?.inherits ? `Everything in ${copy.inherits}, plus:` : "Includes:"}
      </span>
      <ul className="mt-2 flex flex-col gap-1.5">
        {(copy?.points ?? plan.entitlements_json.map((e) => e.replace(/[_:]/g, " "))).map(
          (point) => (
            <li key={point} className="flex gap-2 text-xs text-on-surface">
              <Check className="mt-0.5 size-3.5 shrink-0 text-success" />
              <span>{point}</span>
            </li>
          ),
        )}
      </ul>
    </div>
  )
}

function InfoPair({ label, value }: { label: string; value?: string }) {
  return (
    <span className="flex flex-col gap-0.5">
      <span className="ui-label">{label}</span>
      <span className="text-sm text-on-surface">{value?.trim() ? value : "—"}</span>
    </span>
  )
}

function Th({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <th
      className={cn(
        "ui-label h-9 px-3.5 text-left align-middle font-normal uppercase tracking-wide",
        className,
      )}
    >
      {children}
    </th>
  )
}

function TransactionRowItem({ row }: { row: CreditTransactionRow }) {
  const positive = row.direction === "credit"
  return (
    <tr className="border-b border-outline-variant/50 last:border-b-0">
      <td className="px-3.5 py-2.5 text-xs tabular-nums text-on-surface-variant">
        {formatDateTime(row.created_at)}
      </td>
      <td className="px-3.5 py-2.5">
        <span className="block text-sm text-on-surface first-letter:uppercase">
          {row.reason.replace(/_/g, " ")}
        </span>
        {row.note ? (
          <span className="block truncate text-xs text-on-surface-variant">{row.note}</span>
        ) : null}
      </td>
      <td className="px-3.5 py-2.5 text-xs text-on-surface-variant">{row.bucket}</td>
      <td
        className={cn(
          "px-3.5 py-2.5 text-right text-sm tabular-nums",
          positive ? "text-success" : "text-on-surface",
        )}
      >
        {positive ? "+" : "−"}
        {formatCredits(row.credits)}
      </td>
    </tr>
  )
}

/* ─────────────────────────────── helpers ─────────────────────────────── */

function formatCredits(value: number): string {
  const rounded = Math.round(Number(value) * 100) / 100
  return Number.isInteger(rounded) ? rounded.toLocaleString() : rounded.toFixed(2)
}

function formatPrice(amount: number, currency: string): string {
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency,
      maximumFractionDigits: Number.isInteger(Number(amount)) ? 0 : 2,
    }).format(Number(amount))
  } catch {
    return `${currency} ${formatCredits(amount)}`
  }
}

/** Column headers for the compare table — the tier name without the period. */
const PLAN_LABEL: Record<string, string> = {
  free: "Free",
  starter: "Starter",
  growth: "Growth",
  scale: "Scale",
}

/** Credits are meaningless on their own; runs are not. Rounded, because a
 *  precise "408 runs" claims an accuracy the estimate does not have. */
function approxRuns(credits: number): number {
  const runs = Number(credits) / CREDITS_PER_RUN
  if (runs < 20) return Math.round(runs)
  if (runs < 200) return Math.round(runs / 10) * 10
  return Math.round(runs / 100) * 100
}

/** `platform:browser_step` → "Browser step"; `gmail:send_email` → "gmail · send email". */
function capabilityLabel(capabilityRef: string): string {
  if (capabilityRef.startsWith("platform:")) {
    const word = capabilityRef.slice("platform:".length).replace(/_/g, " ")
    return word.charAt(0).toUpperCase() + word.slice(1)
  }
  const [provider, action] = capabilityRef.split(":")
  return action ? `${provider} · ${action.replace(/_/g, " ")}` : capabilityRef
}

function subjectLabel(subjectType: SubjectType, subjectId: string | null): string {
  if (subjectType === "workflow_run") {
    return subjectId ? `Run #${shortId(subjectId, 6)}` : "Run"
  }
  if (subjectType.startsWith("assistant_")) {
    return `Assistant · ${subjectType.replace("assistant_", "")}`
  }
  return subjectType.replace(/_/g, " · ")
}
