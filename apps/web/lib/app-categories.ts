import {
  Calculator,
  Factory,
  Headset,
  Layers,
  ReceiptText,
  ShieldCheck,
  TrendingUp,
  Truck,
  Users,
  Wallet,
  type LucideIcon,
} from "lucide-react"

/**
 * The nine categories an app can be listed under.
 *
 * The SAME vocabulary `workflow_template.category` already uses, deliberately:
 * apps and templates describe the same business in the same words, and two
 * lists drifting apart is how a marketplace ends up with both "inventory" and
 * "operations" meaning one shelf. The server closes the set on the way in
 * (`AppCategory`), so this list and that one have to agree.
 *
 * A fixed picker rather than a text field for the same reason — free text turns
 * nine shelves into fifteen within a month, and nothing can merge them after.
 */
export const APP_CATEGORIES = [
  "operations",
  "accounting",
  "sales",
  "customer",
  "payments",
  "people",
  "tax",
  "compliance",
  "logistics",
] as const

export type AppCategory = (typeof APP_CATEGORIES)[number]

/**
 * What each category LOOKS like: its icon and its tone.
 *
 * Keyed by `AppCategory`, so a category without an entry is a type error rather
 * than a silent fallback. That is the whole point of this table existing: the one
 * it replaces was keyed on an older vocabulary (`gst`, `epfo-pf`, `mca-roc`,
 * `fintech`…) that matched no row in the database, so 44 of 52 templates rendered
 * the same grey wrench labelled "Workflow".
 *
 * Tones follow the app-accent formula (`bg-<tone>-500` solid, white glyph), so a
 * category tile and an app tile are the same object in two colours rather than
 * two different ideas about what a tile is.
 */
const CATEGORY_META: Record<
  AppCategory,
  { label: string; icon: LucideIcon; solid: string; tint: string; frame: string }
> = {
  operations: {
    label: "Operations",
    icon: Factory,
    solid: "bg-violet-500 text-white dark:bg-violet-500/90",
    tint: "bg-violet-500/12 text-violet-600 dark:text-violet-400",
    frame: "bg-violet-500/[0.07] dark:bg-violet-500/[0.12]",
  },
  accounting: {
    label: "Accounting",
    icon: Calculator,
    solid: "bg-emerald-500 text-white dark:bg-emerald-500/90",
    tint: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400",
    frame: "bg-emerald-500/[0.07] dark:bg-emerald-500/[0.12]",
  },
  sales: {
    label: "Sales",
    icon: TrendingUp,
    solid: "bg-amber-500 text-white dark:bg-amber-500/90",
    tint: "bg-amber-500/12 text-amber-600 dark:text-amber-400",
    frame: "bg-amber-500/[0.07] dark:bg-amber-500/[0.12]",
  },
  customer: {
    label: "Customer",
    icon: Headset,
    solid: "bg-rose-500 text-white dark:bg-rose-500/90",
    tint: "bg-rose-500/12 text-rose-600 dark:text-rose-400",
    frame: "bg-rose-500/[0.07] dark:bg-rose-500/[0.12]",
  },
  payments: {
    label: "Payments",
    icon: Wallet,
    solid: "bg-teal-500 text-white dark:bg-teal-500/90",
    tint: "bg-teal-500/12 text-teal-600 dark:text-teal-400",
    frame: "bg-teal-500/[0.07] dark:bg-teal-500/[0.12]",
  },
  people: {
    label: "People",
    icon: Users,
    solid: "bg-blue-500 text-white dark:bg-blue-500/90",
    tint: "bg-blue-500/12 text-blue-600 dark:text-blue-400",
    frame: "bg-blue-500/[0.07] dark:bg-blue-500/[0.12]",
  },
  tax: {
    label: "Tax",
    icon: ReceiptText,
    solid: "bg-cyan-600 text-white dark:bg-cyan-500/90",
    tint: "bg-cyan-500/12 text-cyan-700 dark:text-cyan-400",
    frame: "bg-cyan-500/[0.07] dark:bg-cyan-500/[0.12]",
  },
  compliance: {
    label: "Compliance",
    icon: ShieldCheck,
    solid: "bg-indigo-500 text-white dark:bg-indigo-500/90",
    tint: "bg-indigo-500/12 text-indigo-600 dark:text-indigo-400",
    frame: "bg-indigo-500/[0.07] dark:bg-indigo-500/[0.12]",
  },
  logistics: {
    label: "Logistics",
    icon: Truck,
    solid: "bg-orange-500 text-white dark:bg-orange-500/90",
    tint: "bg-orange-500/12 text-orange-600 dark:text-orange-400",
    frame: "bg-orange-500/[0.07] dark:bg-orange-500/[0.12]",
  },
}

/** Anything outside the nine — a legacy row, or a category added server-side
 *  before this table caught up. Deliberately neutral, and deliberately not a
 *  guess at which shelf it belongs on. */
const CATEGORY_FALLBACK = {
  label: "Other",
  icon: Layers,
  solid: "bg-surface-container-highest text-on-surface-variant",
  tint: "bg-surface-container text-on-surface-variant",
  frame: "bg-surface-container",
} as const

export function categoryMeta(category: string | null | undefined) {
  const key = (category ?? "").toLowerCase() as AppCategory
  return CATEGORY_META[key] ?? CATEGORY_FALLBACK
}

/** Chip styling shared by every category chip in the product: SQUARE, matching
 *  the status badges on the apps table, never a pill. */
export const CATEGORY_CHIP =
  "inline-flex items-center rounded-md border px-2 py-0.5 text-xs font-medium capitalize"
