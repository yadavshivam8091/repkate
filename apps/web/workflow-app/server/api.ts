import { auth } from "@/lib/auth"
import type { SectionSpec } from "@/workflow-app/registry/spec"

/**
 * Server-only client for the product-app API.
 *
 * Apps deliberately do NOT use the browser `apiGet` path: the view is resolved
 * here, on the server, so neither the spec nor the payload ever appears in a
 * browser-observable request. Only rendered HTML crosses the boundary.
 */

const API_BASE =
  process.env.API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_BASE_URL ??
  process.env.NEXT_PUBLIC_API_URL ??
  ""

/** One row, in business language — the only shape that reaches a component. */
export type AppRecord = {
  /** Opaque handle for row-level calls (expand). Never a label, never shown. */
  ref: string
  subject: string
  title: string | null
  stage: string | null
  stage_label: string | null
  state: "ok" | "attention" | "pending"
  updated_at: string | null
  fields: Record<string, unknown>
}

/** One "12 at Interview" number — lens-named, SQL-counted. */
export type StageTile = { label: string; count: number }

/** One milestone of an expanded row, never a step name. */
export type TimelineEntry = {
  label: string
  state: "done" | "failed" | "upcoming"
  at: string | null
}

export type RowDetail = { record: AppRecord; timeline: TimelineEntry[] }

export type DesignStatus = "planned" | "pending" | "ready" | "failed" | "unpublished"

export type SectionView = {
  id: string
  name: string
  icon: string | null
  position: number
  /** What backs it. A COLUMN on the sections table, never a section break. */
  kind: "workflow" | "connector" | "agent"
  /** A section exists before its design does. */
  design_status: DesignStatus
  design_error: string | null
  /** A republish changed the workflow and this screen was rebuilt to match. */
  needs_review: boolean
  /** Empty until the design completes. Server-side only. */
  spec: Partial<SectionSpec>
  is_live: boolean
  dormant_reason: string | null
  rows: AppRecord[]
  total_rows: number
  attention_rows: number
  next_run_at: string | null
  /** True: a schedule/poller/webhook starts this on its own — a manual button
   *  would only invite duplicate work, so the action is hidden. False:
   *  nothing else starts it, so the screen must offer the action itself. */
  is_automatic: boolean
  stage_tiles: StageTile[]
  /** Pass to `getSectionRows` to continue past this embedded page. */
  next_cursor: string | null
}

/** One figure Overview leads with. Derived server-side; `count` is the integer
 *  behind `value`, present only when the value is a plain number. */
export type AppTile = {
  id: string
  label: string
  value: string
  count: number | null
  tone: "plain" | "urgent" | "positive"
  note: string | null
}

/** One day of the app's trend. Every day in the window is present, zeroes
 *  included — a chart that hides its zeroes describes a different week. */
export type TrendPoint = { day: string; runs: number; failed: number }

export type AppView = {
  id: string
  slug: string
  name: string
  description: string | null
  icon: string | null
  accent: string | null
  status: string
  /** The caller's ACCOUNT role (owner/admin/member) — apps add no roles. */
  role: string
  can_run: boolean
  can_manage: boolean
  sections: SectionView[]
  tiles: AppTile[]
  trend: TrendPoint[]
  /** App-level chrome; `overview` is an interface.v2 home page when composed. */
  spec?: { overview?: unknown } | null
}

async function serverFetch<T>(path: string, init: RequestInit = {}): Promise<T | null> {
  const session = await auth()
  if (!session?.accessToken) return null
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: {
      ...init.headers,
      Authorization: `Bearer ${session.accessToken}`,
      Accept: "application/json",
    },
    // Always fresh: rows change constantly and this is per-user data.
    cache: "no-store",
  })
  if (!res.ok) return null
  return (await res.json()) as T
}

/** One thing waiting on a human. `kind` is a closed set the renderer switches
 *  on; the machine's own interaction types never reach here. */
export type InboxItem = {
  id: string
  kind: "approval" | "code" | "sign_in" | "connect" | "input"
  title: string
  detail: string | null
  section_id: string | null
  section_name: string | null
  expires_at: string | null
}

/** A PUBLIC app as it would look once installed — layout, zero rows.
 *
 *  Lives on the app surface, not the platform, because rendering an app is
 *  this surface's job — the two never import each other (see the
 *  no-restricted-imports rule). The platform embeds this page instead. */
export async function getGalleryPreview(appId: string): Promise<AppView | null> {
  return serverFetch<AppView>(`/api/v1/apps/gallery/${encodeURIComponent(appId)}/preview`)
}

export async function getAppDashboard(slug: string): Promise<AppView | null> {
  return serverFetch<AppView>(`/api/v1/apps/by-slug/${encodeURIComponent(slug)}/dashboard`)
}

/** Continue a section's rows past the page the dashboard embedded. Rows only
 *  — no spec, no tiles, no other sections — so this never recomputes them. */
export async function getSectionRows(
  appId: string,
  sectionId: string,
  cursor: string,
): Promise<{ rows: AppRecord[]; next_cursor: string | null } | null> {
  return serverFetch(
    `/api/v1/apps/${appId}/sections/${sectionId}/rows?cursor=${encodeURIComponent(cursor)}`,
  )
}

/** One row expanded: its milestone timeline, never a step name. */
export async function getSectionRow(
  appId: string,
  sectionId: string,
  ref: string,
): Promise<RowDetail | null> {
  return serverFetch(
    `/api/v1/apps/${appId}/sections/${sectionId}/rows/${encodeURIComponent(ref)}`,
  )
}

/** One line of the app's story: a run it performed, or a decision a person
 *  made. The two arrive merged and already sorted — a reader does not think in
 *  sources, so the component does not either. */
export type ActivityEntry = {
  id: string
  kind: "run" | "decision"
  /** The sentence, written server-side. Components render it, never compose it. */
  summary: string
  at: string
  /** A run's outcome. Null for a decision, which has no outcome beyond
   *  having been made. */
  state: "ok" | "attention" | "pending" | null
  section_id: string | null
  section_name: string | null
  /** WHO, for a decision — the id, never a name. Compare it to the viewer's own
   *  to render "You" or "A teammate", the way the apps list already does. */
  actor_user_id: string | null
  /** The label for a non-human actor (a scheduler, the publish worker). */
  actor_label: string | null
  /** A run's milestones, in the lens's words. Empty for a decision. */
  steps: TimelineEntry[]
}

/** What has happened in this app lately, newest first. */
export async function getAppActivity(
  appId: string,
  limit = 40,
): Promise<ActivityEntry[]> {
  return (
    (await serverFetch<ActivityEntry[]>(
      `/api/v1/apps/${appId}/activity?limit=${limit}`,
    )) ?? []
  )
}

/**
 * Whose data this is — the business name, or the person's own for an individual
 * account. Shown at the head of the rail so nobody can be unsure which
 * account's records they are looking at.
 *
 * From `/auth/me`, which already returns it, rather than a new field on the app
 * view: the answer is the same for every app in the account, so making the app
 * endpoint carry it would decrypt the same PII once per app page.
 */
export async function getOwnerName(): Promise<string | null> {
  const me = await serverFetch<{
    account?: { company_name?: string | null }
    profile?: { first_name?: string | null; last_name?: string | null }
  }>("/api/v1/auth/me")
  if (!me) return null
  const company = me.account?.company_name?.trim()
  if (company) return company
  const person = [me.profile?.first_name, me.profile?.last_name]
    .filter(Boolean)
    .join(" ")
    .trim()
  return person || null
}

/**
 * Someone who can open this app, in the app's own words.
 *
 * Access is the ACCOUNT's, not the app's: there is no per-app permission model,
 * so everyone in the account can open every app in it. That is why this is read
 * only here — the list is a statement of fact, and the place to change it is
 * the one place that owns it.
 */
export type AppMember = {
  user_id: string
  name: string
  email: string | null
  role: string
  /** `active` | `invited` — an invitation that has not been accepted can still
   *  open nothing, so the distinction is worth showing. */
  status: string
}

export async function getAppMembers(): Promise<AppMember[]> {
  const rows = await serverFetch<
    Array<{
      user_id: string
      role_key?: string | null
      role?: string | null
      first_name: string | null
      last_name: string | null
      email: string | null
      status: string | null
    }>
  >("/api/v1/auth/members")
  if (!rows) return []
  return rows.map((row) => ({
    user_id: row.user_id,
    name:
      [row.first_name, row.last_name].filter(Boolean).join(" ") ||
      row.email ||
      "Unknown",
    email: row.email,
    role: row.role ?? row.role_key ?? "member",
    status: row.status ?? "active",
  }))
}

/** What this app is waiting on, soonest deadline first (the server sorts). */
export async function getInbox(appId: string): Promise<InboxItem[]> {
  return (await serverFetch<InboxItem[]>(`/api/v1/apps/${appId}/inbox`)) ?? []
}

/** Acknowledge a section whose workflow changed under it. */
export async function markReviewed(appId: string, sectionId: string): Promise<boolean> {
  const session = await auth()
  if (!session?.accessToken) return false
  const res = await fetch(
    `${API_BASE}/api/v1/apps/${appId}/sections/${sectionId}/reviewed`,
    {
      method: "POST",
      headers: { Authorization: `Bearer ${session.accessToken}` },
      cache: "no-store",
    },
  )
  return res.ok
}

/** Answer one waiting item. The backend resumes whatever was parked on it. */
export async function respondToItem(
  appId: string,
  itemId: string,
  response: Record<string, unknown>,
): Promise<{ ok: boolean; error?: string }> {
  const session = await auth()
  if (!session?.accessToken) return { ok: false, error: "Not signed in" }
  const res = await fetch(
    `${API_BASE}/api/v1/apps/${appId}/inbox/${encodeURIComponent(itemId)}/respond`,
    {
      method: "POST",
      headers: {
        Authorization: `Bearer ${session.accessToken}`,
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify({ response }),
      cache: "no-store",
    },
  )
  if (res.ok) return { ok: true }
  const detail = await res.json().catch(() => null)
  return { ok: false, error: detail?.error?.message ?? "" }
}

type Wrote = { ok: true } | { ok: false; error: string }

async function serverWrite(
  path: string,
  method: "PATCH" | "POST",
  body: unknown,
): Promise<Wrote> {
  const session = await auth()
  if (!session?.accessToken) return { ok: false, error: "Not signed in" }
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers: {
      Authorization: `Bearer ${session.accessToken}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify(body),
    cache: "no-store",
  })
  if (res.ok) return { ok: true }
  const detail = await res.json().catch(() => null)
  return { ok: false, error: detail?.error?.message ?? "That didn't save." }
}

/** The app's own details: what it is called, what it is for, and its tile.
 *
 *  Not its address. An app's URL is fixed the moment it exists, because every
 *  link anybody has shared to it is that URL. */
export async function updateApp(
  appId: string,
  body: {
    name?: string
    description?: string | null
    icon?: string | null
    accent?: string | null
  },
): Promise<Wrote> {
  return serverWrite(`/api/v1/apps/${appId}`, "PATCH", body)
}

/** Rename a section, or change its place in the app. */
export async function updateSection(
  appId: string,
  sectionId: string,
  body: { name?: string; position?: number },
): Promise<Wrote> {
  return serverWrite(
    `/api/v1/apps/${appId}/sections/${sectionId}`,
    "PATCH",
    body,
  )
}

/** Submit a section's action. Field names are the workflow's input names, so
 *  the values pass straight through; the backing workflow stays server-side. */
export async function submitSectionAction(
  appId: string,
  sectionId: string,
  inputs: Record<string, unknown>,
): Promise<{ ok: boolean; error?: string }> {
  const session = await auth()
  if (!session?.accessToken) return { ok: false, error: "Not signed in" }
  const res = await fetch(`${API_BASE}/api/v1/apps/${appId}/sections/${sectionId}/run`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${session.accessToken}`,
      "Content-Type": "application/json",
      Accept: "application/json",
    },
    body: JSON.stringify({ inputs }),
    cache: "no-store",
  })
  if (res.ok) return { ok: true }
  const detail = await res.json().catch(() => null)
  return { ok: false, error: detail?.error?.message ?? "" }
}
