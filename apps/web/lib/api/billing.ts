import { apiGet, apiPost } from "@/lib/api/client"

/**
 * Credit billing — read-only from the client.
 *
 * Credits move through the usage queue or through ops-only paths; nothing here
 * can change a balance, which is why every function is a GET.
 */

export type SpendCategory =
  | "browser"
  | "connector"
  | "assistant"
  | "ai"
  | "notification"
  | "run"

export type SubjectType =
  | "workflow_run"
  | "assistant_slack"
  | "assistant_whatsapp"
  | "assistant_teams"
  | "notification_email"
  | "notification_whatsapp"

export type TransactionReason =
  | "usage_charge"
  | "plan_grant"
  | "topup"
  | "promo"
  | "refund"
  | "correction"
  | "expiry"

/** `CreditAccountOut` — the balance and the two buckets behind it. */
export type CreditAccount = {
  account_id: string
  /** Total. MAY BE NEGATIVE: a run already underway is never killed for credit. */
  balance: number
  /** From the plan. Expires at the credit-period boundary. */
  balance_granted: number
  /** Bought. Never expires, and where an overdraft sits. */
  balance_purchased: number
  block_below: number
  low_balance_threshold: number
  blocked_at: string | null
  block_reason: string | null
}

export type BillingPlan = {
  id: string
  code: string
  name: string
  description: string
  credits_included: number
  credit_grant_period: "monthly" | "annual"
  billing_period: "monthly" | "annual"
  price_amount: number
  currency: string
  entitlements_json: string[]
  is_active: boolean
  sort_order: number
}

export type BillingSubscription = {
  id: string
  plan_id: string
  status: "trialing" | "active" | "past_due" | "canceled" | "expired"
  period_start: string
  period_end: string
  credit_period_start: string
  credit_period_end: string
  cancel_at_period_end: boolean
}

export type BillingOverview = {
  account: CreditAccount
  subscription: BillingSubscription | null
  plan: BillingPlan | null
  /** Shown as a SECOND number, never merged into the balance. */
  credits_expiring_at: string | null
  credits_expiring: number | null
}

export type UsageRow = {
  id: string
  subject_type: SubjectType
  subject_id: string | null
  capability_ref: string
  /** May be 0 — free capabilities are still recorded. */
  credits: number
  unit_credits: number | null
  created_at: string
}

export type CreditTransactionRow = {
  id: string
  direction: "debit" | "credit"
  reason: TransactionReason
  bucket: "granted" | "purchased"
  credits: number
  usage_id: string | null
  note: string | null
  created_at: string
}

export type DailySpend = {
  day: string
  total: number
  by_category: Partial<Record<SpendCategory, number>>
}

export type CapabilitySpend = {
  capability_ref: string
  category: SpendCategory
  credits: number
  executions: number
}

export type UsageSummary = {
  period_start: string
  period_end: string
  total_credits: number
  daily: DailySpend[]
  by_capability: CapabilitySpend[]
}

/** GET /api/v1/billing/overview — balance, plan and what expires when. */
export async function getBillingOverview(): Promise<BillingOverview> {
  return apiGet<BillingOverview>("/api/v1/billing/overview")
}

/** GET /api/v1/billing/usage-summary — the burn chart and the breakdown. */
export async function getUsageSummary(days = 30): Promise<UsageSummary> {
  return apiGet<UsageSummary>("/api/v1/billing/usage-summary", { params: { days } })
}

/** GET /api/v1/billing/usage — what was consumed, newest first. */
export async function listUsage(limit = 20, offset = 0): Promise<UsageRow[]> {
  return apiGet<UsageRow[]>("/api/v1/billing/usage", { params: { limit, offset } })
}

/** GET /api/v1/billing/transactions — why the balance is what it is. */
export async function listCreditTransactions(
  limit = 20,
  offset = 0,
): Promise<CreditTransactionRow[]> {
  return apiGet<CreditTransactionRow[]>("/api/v1/billing/transactions", {
    params: { limit, offset },
  })
}

/** GET /api/v1/billing/plans */
export async function listBillingPlans(): Promise<BillingPlan[]> {
  return apiGet<BillingPlan[]>("/api/v1/billing/plans")
}

/** The five chart series. `run` and `notification` fold into `other`: the
 *  validated palette has five slots, and a 6th hue would have to be generated —
 *  which is exactly what a categorical palette must never do. */
export const CHART_CATEGORIES = [
  { key: "browser", label: "Browser", token: "var(--credit-browser)" },
  { key: "connector", label: "Connectors", token: "var(--credit-connector)" },
  { key: "assistant", label: "Assistant", token: "var(--credit-assistant)" },
  { key: "ai", label: "AI steps", token: "var(--credit-ai)" },
  { key: "other", label: "Other", token: "var(--credit-other)" },
] as const

export type ChartCategory = (typeof CHART_CATEGORIES)[number]["key"]

/** Six backend categories → five chart series, in fixed order. */
export function toChartCategory(category: SpendCategory): ChartCategory {
  if (category === "browser" || category === "connector" || category === "assistant") {
    return category
  }
  if (category === "ai") return "ai"
  return "other"
}

/**
 * Start checkout for a plan.
 *
 * The provider hosts the payment page — we never see a card, which is what keeps
 * us out of PCI scope and inside RBI's card-on-file rules. So the contract is
 * one POST that returns a URL, and the browser goes there.
 *
 * NOT BUILT YET on the server: no provider is wired, so this 404s and callers
 * are expected to say so rather than pretend. When the endpoint lands, nothing
 * here changes.
 */
export async function beginPlanCheckout(planCode: string): Promise<void> {
  const { checkout_url } = await apiPost<{ checkout_url: string }>(
    "/api/v1/billing/checkout",
    { plan_code: planCode },
  )
  // Same-tab, not window.open: this runs after an await, and every popup
  // blocker treats a deferred window.open as a popup.
  window.location.assign(checkout_url)
}

/**
 * Stop the plan renewing at the end of the paid term, or undo that.
 *
 * This is the half of a cancellation WE own — the entitlement. The recurring
 * mandate lives at the payment provider (Razorpay subscription, UPI Autopay) and
 * can only be stopped through its API; a customer can also revoke it from their
 * own UPI app, entirely outside this UI, which is why the provider's webhook —
 * not this call — is the source of truth for whether money still moves.
 *
 * Nothing is deleted and no credits move: the allowance stands until the period
 * ends, purchased credits never expire, and the account then falls back to Free.
 */
export async function setPlanCancellation(canceled: boolean): Promise<BillingSubscription> {
  return apiPost<BillingSubscription>(
    `/api/v1/billing/subscription/${canceled ? "cancel" : "resume"}`,
    {},
  )
}
