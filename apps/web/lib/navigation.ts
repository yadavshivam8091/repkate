import appShell from "@/config/app-shell.json"
import {
  Activity,
  Bell,
  Blocks,
  BookCopy,
  Bot,
  ChartLine,
  ChartNoAxesCombined,
  CircleHelp,
  CirclePlay,
  Database,
  FileText,
  Home,
  KeyRound,
  LayoutDashboard,
  LayoutGrid,
  LockKeyhole,
  MoonStar,
  History,
  Library,
  Plug,
  Plug2,
  Plus,
  Radio,
  Settings2,
  ShieldCheck,
  Users,
  Wallet,
  Waypoints,
  Workflow,
  type LucideIcon,
} from "lucide-react"

type IconKey =
  | "Activity"
  | "Bell"
  | "Blocks"
  | "BookCopy"
  | "Bot"
  | "ChartLine"
  | "ChartNoAxesCombined"
  | "CircleHelp"
  | "CirclePlay"
  | "Database"
  | "FileText"
  | "Home"
  | "KeyRound"
  | "LayoutDashboard"
  | "LayoutGrid"
  | "LockKeyhole"
  | "MoonStar"
  | "History"
  | "Library"
  | "Plug"
  | "Plug2"
  | "Plus"
  | "Radio"
  | "Settings2"
  | "ShieldCheck"
  | "Users"
  | "Wallet"
  | "Waypoints"
  | "Workflow"

type JsonNavItem = {
  title: string
  pageTitle?: string
  href: string
  icon: IconKey
  i18nKey?: string
  children?: JsonNavItem[]
}

type JsonTopbarAction = {
  id: string
  icon: IconKey
  label: string
  hasDot?: boolean
}

export type NavItem = {
  title: string
  pageTitle?: string
  href: string
  icon: LucideIcon
  /** Key into the `nav` message catalog; falls back to `title` if absent. */
  i18nKey?: string
}

export type NavGroup = NavItem & {
  children?: NavItem[]
}

/** A labelled, collapsible run of nav items ("Workspace", "Insights", …). */
export type NavSection = {
  id: string
  /** Omit for an unlabelled run — it renders with no header and can't collapse. */
  label?: string
  i18nKey?: string
  /** Start folded. Remembered per-user after the first toggle. */
  defaultCollapsed?: boolean
  items: NavGroup[]
}

type JsonNavSection = {
  id: string
  label?: string
  i18nKey?: string
  defaultCollapsed?: boolean
  items: JsonNavItem[]
}

type JsonCreateItem = {
  title: string
  description?: string
  href: string
  //: Which chooser this item raises instead of navigating. Absent = a plain
  //: link. The dialogs themselves live in the feature that owns them.
  opens?: "workflow" | "app"
  icon: IconKey
}

export type TopbarAction = {
  id: string
  icon: LucideIcon
  label: string
  hasDot?: boolean
}

const iconMap: Record<IconKey, LucideIcon> = {
  Activity,
  Bell,
  Blocks,
  BookCopy,
  Bot,
  ChartLine,
  ChartNoAxesCombined,
  CircleHelp,
  CirclePlay,
  Database,
  FileText,
  Home,
  KeyRound,
  LayoutDashboard,
  LayoutGrid,
  LockKeyhole,
  MoonStar,
  History,
  Library,
  Plug,
  Plug2,
  Plus,
  Radio,
  Settings2,
  ShieldCheck,
  Users,
  Wallet,
  Waypoints,
  Workflow,
}

function withIcon<T extends { icon: IconKey }>(item: T) {
  return {
    ...item,
    icon: iconMap[item.icon],
  }
}

function mapNavItem(item: JsonNavItem): NavGroup {
  return {
    title: item.title,
    pageTitle: item.pageTitle,
    href: item.href,
    icon: iconMap[item.icon],
    i18nKey: item.i18nKey,
    children: item.children?.map((child) => ({
      title: child.title,
      pageTitle: child.pageTitle,
      href: child.href,
      icon: iconMap[child.icon],
      i18nKey: child.i18nKey,
    })),
  }
}

export const appBrand = appShell.brand
export const topbarConfig = {
  searchPlaceholder: appShell.topbar.searchPlaceholder,
  shortcutLabel: appShell.topbar.shortcutLabel,
  actions: (appShell.topbar.actions as JsonTopbarAction[]).map(
    (action): TopbarAction => withIcon(action)
  ),
}
/** The primary action, which is NOT a nav destination — several different
 *  things can be created, so it renders as a menu above the nav. */
export const createMenu = {
  label: appShell.create.label,
  items: (appShell.create.items as JsonCreateItem[]).map((item) => ({
    title: item.title,
    description: item.description,
    /** Still here for an item that only navigates — and as the fallback if a
     *  chooser is ever removed. */
    href: item.href,
    opens: item.opens,
    icon: iconMap[item.icon],
  })),
}

/** The sidebar's grouped nav. Sections are DATA, so re-ordering or renaming a
 *  group is a JSON edit — see config/app-shell.json. */
export const navSections: NavSection[] = (
  appShell.navSections as JsonNavSection[]
).map((section) => ({
  id: section.id,
  label: section.label,
  i18nKey: section.i18nKey,
  defaultCollapsed: section.defaultCollapsed,
  items: section.items.map(mapNavItem),
}))

/** Flattened, for anything that just wants "every nav destination" — page
 *  titles, breadcrumbs, command palette. Grouping is a rendering concern. */
const primaryNav: NavGroup[] = navSections.flatMap((section) => section.items)
export const footerNav: NavItem[] = (appShell.footerNav as JsonNavItem[]).map(
  (item): NavItem => ({
    title: item.title,
    href: item.href,
    icon: iconMap[item.icon],
    i18nKey: item.i18nKey,
  })
)
export function getPageTitle(pathname: string) {
  for (const group of primaryNav) {
    if (pathname === group.href || pathname.startsWith(`${group.href}/`)) {
      if (!group.children) return group.pageTitle ?? group.title

      const matchingChild = group.children.find(
        (child) => pathname === child.href || pathname.startsWith(`${child.href}/`)
      )

      return matchingChild?.pageTitle ?? matchingChild?.title ?? group.pageTitle ?? group.title
    }
  }

  for (const item of footerNav) {
    if (pathname === item.href || pathname.startsWith(`${item.href}/`)) {
      return item.pageTitle ?? item.title
    }
  }

  return "Dashboard"
}

/** One crumb of the trail: a label, and where it goes (null = current page). */
export type Crumb = { label: string; href: string | null }

/** Segments that carry no meaning of their own — they exist to namespace a
 *  child route, so showing them as a crumb only adds a dead word to the trail. */
const PASSTHROUGH_SEGMENTS = new Set(["workflowapp"])

/** An id-looking segment ("wf_01M0E…", a uuid) is a THING, not a section: the
 *  page itself supplies its real name, so the trail shows a short id until it
 *  does. */
function isIdSegment(segment: string): boolean {
  return (
    segment.includes("_") ||
    /^[0-9a-f]{8}-[0-9a-f]{4}/i.test(segment) ||
    /^[0-9a-f]{16,}$/i.test(segment)
  )
}

function humanize(segment: string): string {
  const spaced = segment.replace(/[-_]+/g, " ")
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

/**
 * The trail for a pathname, built from the nav config plus the path itself —
 * so no page renders its own breadcrumb and none of them can drift.
 *
 * `/runs/8f3ac1` → [Runs → /runs] [#8f3ac1 → null]
 * `/workflows/wf_01/activity` → [Workflows → /workflows] [wf_01 → /workflows/wf_01] [Activity → null]
 */
export function getBreadcrumb(pathname: string): Crumb[] {
  const segments = pathname.split("/").filter(Boolean)
  const crumbs: Crumb[] = []
  let href = ""

  for (const [i, segment] of segments.entries()) {
    href += `/${segment}`
    if (PASSTHROUGH_SEGMENTS.has(segment)) continue
    const last = i === segments.length - 1
    const label = isIdSegment(segment)
      ? `#${segment.length > 10 ? segment.slice(-6) : segment}`
      : // A known destination keeps the name the nav gives it.
        (primaryNav.find((group) => group.href === href)?.title ?? humanize(segment))
    // A crumb links only if that path is a real page: `/apps/{id}` and
    // `/apps/gallery` are trail SEGMENTS with nothing to open.
    crumbs.push({ label, href: last || !isKnownRoute(href) ? null : href })
  }

  return crumbs
}

/**
 * Every route the app actually serves, as patterns (`[x]` matches one segment).
 * The frame's back arrow and its crumb links are checked against this: stripping
 * the last segment off a path is NOT a parent — `/apps/{id}/setup` has no
 * `/apps/{id}` page and `/chat/{id}` has no `/chat`, and both 404'd.
 *
 * Mirrors the `page.tsx` files under app/. Adding a route means adding it here.
 */
const ROUTES = [
  "/",
  "/dashboard",
  "/apps",
  "/apps/new",
  "/apps/marketplace",
  "/apps/gallery/[id]",
  "/apps/[id]/setup",
  "/apps/[id]/versions",
  "/chat/[id]",
  "/integrations",
  "/integrations/callback",
  "/integrations/connectors",
  "/library",
  "/library/agents",
  "/library/apps",
  "/library/workflows",
  "/runs",
  "/runs/[runId]",
  "/settings",
  "/templates",
  "/templates/[id]",
  "/workflows",
  "/workflows/new",
  "/workflows/[id]",
  "/workflows/[id]/activity",
  "/workflows/[id]/outputs",
  "/ops",
  "/ops/team",
  "/ops/templates",
  "/ops/templates/[id]",
] as const

function isKnownRoute(pathname: string): boolean {
  const segments = pathname.split("/").filter(Boolean)
  return ROUTES.some((route) => {
    const pattern = route.split("/").filter(Boolean)
    if (pattern.length !== segments.length) return false
    return pattern.every((part, i) => part.startsWith("[") || part === segments[i])
  })
}

/** Where the frame's back arrow goes: the nearest ANCESTOR THAT EXISTS, so the
 *  arrow can never land on a 404. Null at a root, and null when nothing above
 *  the current path is a real page. */
export function getParentHref(pathname: string): string | null {
  const segments = pathname.split("/").filter(Boolean)
  for (let cut = segments.length - 1; cut >= 1; cut--) {
    const candidate = `/${segments.slice(0, cut).join("/")}`
    if (isKnownRoute(candidate)) return candidate
  }
  return null
}
