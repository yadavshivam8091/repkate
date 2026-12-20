import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api/client"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import type { ClarificationItem } from "@/lib/sdk/contract/interactions"

/**
 * PLATFORM-side app management: listing, creating, composing.
 *
 * Distinct from `workflow-app/server/api.ts` on purpose. That one is
 * server-only and renders the app surface (its payload must never reach the
 * browser). This one is ordinary platform CRUD from the dashboard, and uses
 * the same browser client as every other platform screen.
 */

export type AppListSection = {
  id: string
  name: string
  is_live: boolean
}

export type AppListItem = {
  id: string
  slug: string
  name: string
  description: string | null
  icon: string | null
  accent: string | null
  /** `draft` while someone is still building it, `active` once activated. */
  status: string
  section_count: number
  has_dormant_section: boolean
  /** Per-section state. Lets a card say WHICH part needs setup, not just that
   *  something does. Free — the endpoint already walked them. */
  sections: AppListSection[]
  /** Installed from the marketplace rather than built by this account.
   *  Provenance, not status — an installed copy is fully yours. */
  is_installed: boolean
  /** Listed publicly in the marketplace. */
  is_published: boolean
  /** Which marketplace shelf it is on, so the listing dialog opens on what it
   *  already says. Null while unlisted. */
  category: string | null
  /** In the team's sidebar. Per account: an app is a team surface, so a pin
   *  only its author could see would be the opposite of shipping it. */
  pinned: boolean
  /** What it is MADE OF, as a number — bumped by shape changes only (a part
   *  added or removed, a section re-designed, activation), never by a rename. */
  version: number
  updated_at: string | null
  /** Actor ids, not names: names sit behind PII encryption in another module,
   *  and "you or a teammate" is the question a list actually answers. */
  created_by: string | null
  updated_by: string | null
}

export type AppSummary = {
  id: string
  slug: string
  name: string
  description: string | null
  icon: string | null
  accent: string | null
  status: string
}

/** One section: an existing workflow, or a template to create one from.
 *
 *  Exactly one of `workflow_id` / `template_id`. With a template, `operations`
 *  carries what the setup card collected — the workflow is created as a draft
 *  with those values already in it, so a user assembling an app from three
 *  templates never has to create three workflows first and come back. */
export type SectionDraft = {
  name: string
  /** Exactly one of these three says what backs the part. */
  workflow_id?: string
  template_id?: string
  /** A `connector.*` / `agent.*` / `browser.*` capability — the smallest part
   *  there is. The server turns it into a one-step workflow, so from then on it
   *  is indistinguishable from any other part: same runs, same rows, same
   *  publish. The ref is kept as provenance so the part's screen comes from the
   *  capability's own schema instead of costing a model call. */
  capability_ref?: string
  operations?: WorkflowOperation[]
  /** Prefilled inputs for a `capability_ref` part. A filled field becomes that
   *  input's default and the part stops asking; anything left out is asked on
   *  every run. */
  values?: Record<string, unknown>
  icon?: string | null
}

export type CreateAppRequest = {
  name: string
  /** Start it as a draft: it exists — so the work is not the browser's to lose
   *  — but stays out of the gallery until it is activated. */
  draft?: boolean
  description?: string | null
  icon?: string | null
  accent?: string | null
  sections: SectionDraft[]
}

export type GallerySection = {
  id: string
  name: string
  icon: string | null
}

export type GalleryItem = {
  id: string
  name: string
  description: string | null
  icon: string | null
  accent: string | null
  category: string | null
  /** Already installed here — the card offers opening, not installing. */
  installed: boolean
  /** Published by this account. */
  is_mine: boolean
  sections: GallerySection[]
  /** Promoted by whoever curates the marketplace — never by the publisher. */
  featured: boolean
  /** Connector slugs this app touches, across all its parts. */
  providers: string[]
  /** Steps across every part — a rough size, not a promise about any one. */
  step_count: number
  /** Teams running a live copy. Archived copies and drafts do not count. */
  install_count: number
}

/** A section while an app is being switched on. The one platform-side view
 *  that names a workflow, because connecting and editing are its whole job. */
export type SetupSection = {
  section_id: string
  name: string
  workflow_id: string | null
  is_live: boolean
  design_status: string
}

/** How one section fared when the app was switched on. */
export type SectionPublish = {
  section_id: string
  name: string
  live: boolean
  /** Why it did not go live. Null when it did, or when it already was. */
  error: string | null
}

/** The result of pressing Publish.
 *
 * `outstanding` is deduped across sections — two sections needing Gmail is ONE
 * thing to connect, asked once. When it is non-empty, NOTHING was published:
 * an app live in parts is not a state a user should be in. */
export type AppPublish = {
  live: boolean
  sections: SectionPublish[]
  outstanding: ClarificationItem[]
}

/** GET /api/v1/apps */
export async function listApps(): Promise<AppListItem[]> {
  return apiGet<AppListItem[]>("/api/v1/apps")
}

/** GET /api/v1/apps/gallery — public apps from every account. */
export async function listGallery(): Promise<GalleryItem[]> {
  return apiGet<GalleryItem[]>("/api/v1/apps/gallery")
}

/** One section's setup card, before anything is copied. The template id stays
 *  server-side: a public app describes what it does, never what it is built on. */
export type GallerySectionSetup = {
  section_id: string
  name: string
  operations: WorkflowOperation[]
  changes: { index: number; op: string; label: string }[]
  missing: ClarificationItem[]
  /** Set when this section can't be copied at all — install the rest. */
  error: string | null
}

/** GET /api/v1/apps/gallery/{id}/setup — ask before copying. */
export async function getGallerySetup(appId: string): Promise<GallerySectionSetup[]> {
  return apiGet<GallerySectionSetup[]>(`/api/v1/apps/gallery/${appId}/setup`)
}

/** POST /api/v1/apps/gallery/{id}/install — copies it in as drafts.
 *
 *  `operations` carries what each section's card collected, keyed by section id,
 *  so the copy lands with those values already in it. */
export async function installFromGallery(
  appId: string,
  body: {
    name?: string
    sections?: string[]
    operations?: Record<string, WorkflowOperation[]>
    /** Copy it now, but as a draft the builder finishes and activates. */
    draft?: boolean
  } = {},
): Promise<AppSummary> {
  return apiPost<AppSummary>(`/api/v1/apps/gallery/${appId}/install`, body)
}

/** GET /api/v1/apps/{id}/setup — account admin only. */
export async function getAppSetup(appId: string): Promise<SetupSection[]> {
  return apiGet<SetupSection[]>(`/api/v1/apps/${appId}/setup`)
}

/** POST /api/v1/apps/{id}/publish — switches the whole app on.
 *
 *  One call for every section. Sections already live are skipped, so pressing
 *  it again after adding one does the right thing instead of re-deploying
 *  healthy ones. */
export async function publishApp(appId: string): Promise<AppPublish> {
  return apiPost<AppPublish>(`/api/v1/apps/${appId}/publish`, {})
}

/** POST /api/v1/apps — account admin only. */
export async function createApp(body: CreateAppRequest): Promise<AppSummary> {
  return apiPost<AppSummary>("/api/v1/apps", body)
}

/** PATCH /api/v1/apps/{id} — an app's own details.
 *
 *  The endpoint has always existed and had NO client, so editing an app that
 *  already exists silently discarded its name, description, glyph and colour:
 *  the wizard's first step wrote them to local state and the last step, for a
 *  live app, sent nothing at all. */
export async function updateApp(
  appId: string,
  body: { name?: string; description?: string | null; icon?: string | null; accent?: string },
): Promise<AppSummary> {
  return apiPatch<AppSummary>(`/api/v1/apps/${appId}`, body)
}

/** PATCH /api/v1/apps/{id}/sections/{sectionId} — rename a part, or move it.
 *
 *  Adding and removing parts were the only edits that reached the server; a
 *  rename had no route at all. */
export async function updateSection(
  appId: string,
  sectionId: string,
  body: { name?: string; icon?: string | null; position?: number },
): Promise<void> {
  await apiPatch<void>(`/api/v1/apps/${appId}/sections/${sectionId}`, body)
}

/** What the app looks like after a section is added — the endpoint returns the
 *  whole view, and the builder needs the new section's id and workflow to keep
 *  editing it. */
export type AddedSection = {
  id: string
  name: string
  position: number
}

export type AppViewAfterAdd = {
  id: string
  sections: AddedSection[]
}

/** POST /api/v1/apps/{id}/sections — account admin only. */
export async function addSection(
  appId: string,
  body: SectionDraft,
): Promise<AppViewAfterAdd> {
  return apiPost<AppViewAfterAdd>(`/api/v1/apps/${appId}/sections`, body)
}

/** One thing this app has stopped and is waiting on a person for.
 *
 *  `kind` is a closed set so the renderer stays finite — the machine's own
 *  interaction types never reach a screen. */
export type InboxItem = {
  id: string
  kind: "approval" | "sign_in" | "code" | "connect" | "input"
  title: string
  detail: string | null
  section_id: string | null
  section_name: string | null
  /** Drives the countdown sort — an OTP that dies in 90s outranks everything. */
  expires_at: string | null
}

/** GET /api/v1/apps/{id}/inbox — what the app is waiting on, soonest first. */
export async function listAppInbox(appId: string): Promise<InboxItem[]> {
  return apiGet<InboxItem[]>(`/api/v1/apps/${appId}/inbox`)
}

/** POST /api/v1/apps/{id}/inbox/{interactionId}/respond — answer one item.
 *
 *  The payload shape belongs to the interaction, not to us: an approval sends
 *  a decision, a code sends the digits. Resuming the parked run happens on the
 *  server, the same way an answer from anywhere else does. */
export async function respondToInboxItem(
  appId: string,
  interactionId: string,
  response: Record<string, unknown>,
): Promise<void> {
  await apiPost<void>(`/api/v1/apps/${appId}/inbox/${interactionId}/respond`, { response })
}

/** POST /api/v1/apps/{id}/activate — a draft becomes a real app.
 *
 *  Not the same as switching it on: its workflows are still drafts and each
 *  section still has to publish. */
export async function activateApp(appId: string): Promise<AppSummary> {
  return apiPost<AppSummary>(`/api/v1/apps/${appId}/activate`, {})
}

/** POST /api/v1/apps/{id}/pin — show it in the team's sidebar, or stop.
 *
 *  Only a live app can be pinned; the server refuses a draft, because a nav
 *  entry that leads nowhere is a bug nobody but its author can diagnose. */
export async function pinApp(appId: string, pinned: boolean): Promise<AppSummary> {
  return apiPost<AppSummary>(`/api/v1/apps/${appId}/pin`, { pinned })
}

/** GET /api/v1/apps/{id}/dashboard — the whole app as it renders.
 *
 *  The same payload shape the gallery preview returns, for an app you own: each
 *  section with its spec and its stage tiles. That is what lets the app's own
 *  page show the SAME "Tracks" and "Shows" lines the marketplace listing does,
 *  instead of a thinner description of the same thing. */
export async function getAppView(appId: string): Promise<AppPreview> {
  return apiGet<AppPreview>(`/api/v1/apps/${appId}/dashboard`)
}

/** DELETE /api/v1/apps/{id}.
 *
 *  An app that was switched on is ARCHIVED — it may have run, and a run whose
 *  app vanished is a record nobody can explain. A draft is genuinely deleted,
 *  along with the workflow copies it made, because those exist only for that
 *  unfinished build. The server decides which, from the app's status. */
export async function archiveApp(appId: string): Promise<void> {
  await apiDelete(`/api/v1/apps/${appId}`)
}

/** GET /api/v1/apps/{id}/versions — what this app was made of, over time. */
export type AppVersion = {
  version: number
  reason: string
  created_at: string
  created_by: string | null
  manifest: Record<string, unknown>
}

export async function listAppVersions(appId: string): Promise<AppVersion[]> {
  return apiGet<AppVersion[]>(`/api/v1/apps/${appId}/versions`)
}

/** POST /api/v1/apps/{id}/versions/{v}/restore — puts the SCREENS back.
 *
 *  Deliberately not the automations: a workflow that has moved on since is
 *  named in `workflows_moved_on` rather than rewound, because changing what a
 *  running automation does is a far larger act than restoring a layout. */
export async function restoreAppVersion(
  appId: string,
  version: number,
): Promise<{ version: number; workflows_moved_on: string[] }> {
  return apiPost(`/api/v1/apps/${appId}/versions/${version}/restore`, {})
}

/** DELETE /api/v1/apps/{id}/sections/{sectionId} — refused while a run is in flight. */
export async function removeSection(appId: string, sectionId: string): Promise<void> {
  await apiDelete(`/api/v1/apps/${appId}/sections/${sectionId}`)
}

// ─── Gallery preview ─────────────────────────────────────────────────────────

/** GET /api/v1/apps/gallery/{id}/preview — a public app as it WOULD look.
 *
 *  Same shape the installed app surface consumes, with `rows: []` and
 *  `can_run: false`. Safe by construction: specs never contain a workflow id
 *  (see ProductAppSection.spec), so this exposes layout and nothing about how
 *  the app is built. */
export async function getGalleryPreview(appId: string): Promise<AppPreview> {
  return apiGet<AppPreview>(`/api/v1/apps/gallery/${appId}/preview`)
}

/** Only the parts of AppViewOut the preview renders — deliberately narrow, so
 *  a change to the full app view does not silently widen what the gallery
 *  shows a stranger. */
export type AppPreview = {
  id: string
  slug: string
  name: string
  description: string | null
  icon: string | null
  accent: string | null
  status: string
  can_run: boolean
  sections: Array<{
    id: string
    name: string
    icon: string | null
    position: number
    /** What backs it — a column on the section, never a heading it sits under. */
    kind: "workflow" | "connector" | "agent"
    design_status: string
    spec: Record<string, unknown>
    rows: unknown[]
    total_rows: number
    attention_rows: number
    stage_tiles: Array<{ label: string; count: number }>
    is_live: boolean
    needs_review: boolean
    /** True when a schedule, poller or webhook starts it — nothing to press. */
    is_automatic: boolean
    next_run_at: string | null
    dormant_reason: string | null
  }>
}

/** POST /api/v1/apps/{id}/gallery — list this app publicly, or unlist it.
 *
 *  The endpoint already existed and had no client, which is why nothing in the
 *  UI could publish or unlist an app. */
export async function setGalleryListing(
  appId: string,
  body: { public: boolean; category?: string | null },
): Promise<void> {
  await apiPost<void>(`/api/v1/apps/${appId}/gallery`, body)
}

// ─── interface.v2 data (sources, records, history) ───────────────────────────

/** One row as the records endpoint returns it — same shape the app surface draws. */
export type AppRecordOut = {
  ref: string
  subject: string
  title: string | null
  stage: string | null
  stage_label: string | null
  state: "ok" | "attention" | "pending"
  updated_at: string | null
  fields: Record<string, unknown>
}

export type RecordsPage = { rows: AppRecordOut[]; next_cursor: string | null }

/** A resolved source: which of these is set depends on its `kind`. */
export type SourceValue = {
  kind: string
  value?: number | null
  series?: { bucket: string; value: number; split?: string | null }[]
  groups?: { key: string; label: string; value: number }[]
  rows?: AppRecordOut[]
  next_cursor?: string | null
  text?: string | null
  error?: string | null
}

export type HistoryEvent = { at: string | null; label: string; state: string; part: string | null }

/** GET /api/v1/apps/{id}/sections/{sid}/records — one `records` source, a page at a time. */
export async function getSectionRecords(
  appId: string,
  sectionId: string,
  params: { source: string; cursor?: string | null; state?: Record<string, unknown>; sort?: string; limit?: number },
): Promise<RecordsPage> {
  return apiGet<RecordsPage>(`/api/v1/apps/${appId}/sections/${sectionId}/records`, {
    params: {
      source: params.source,
      cursor: params.cursor ?? undefined,
      state: params.state ? JSON.stringify(params.state) : undefined,
      sort: params.sort,
      limit: params.limit,
    },
  })
}

/** GET /api/v1/apps/{id}/sources — every non-row source a page reads, in one call. */
export async function getAppSources(
  appId: string,
  params: { names: string[]; section?: string | null; state?: Record<string, unknown> },
): Promise<{ sources: Record<string, SourceValue> }> {
  return apiGet(`/api/v1/apps/${appId}/sources`, {
    params: {
      names: params.names.join(","),
      section: params.section ?? undefined,
      state: params.state ? JSON.stringify(params.state) : undefined,
    },
  })
}

/** GET /api/v1/apps/{id}/records/{ref}/history — every automation touch on one record. */
export async function getRecordHistory(
  appId: string,
  ref: string,
  sectionId?: string | null,
): Promise<{ events: HistoryEvent[] }> {
  return apiGet(`/api/v1/apps/${appId}/records/${encodeURIComponent(ref)}/history`, {
    params: { section: sectionId ?? undefined },
  })
}

/** One other section's rows that belong to the open record. Read-only. */
export type RelatedGroup = {
  /** That section's id, so clicking a row opens it there. */
  section: string
  /** Its own words, as the list is headed. */
  name: string
  /** What one of ITS rows is called, for the empty state. */
  entity: string
  rows: AppRecordOut[]
  error?: string | null
}

/** GET /api/v1/apps/{id}/records/{ref}/related — what belongs to one record. */
export async function getRecordRelated(
  appId: string,
  ref: string,
  sectionId: string,
): Promise<{ groups: RelatedGroup[] }> {
  return apiGet(`/api/v1/apps/${appId}/records/${encodeURIComponent(ref)}/related`, {
    params: { section: sectionId },
  })
}

/** The closed set of things a button can do that the server carries out. */
export type AppActionName = "run_part" | "edit" | "move_stage" | "add" | "answer" | "export"

export type AppActionRequest = {
  /** Null for a button on the app's home page. */
  section_id: string | null
  action: AppActionName
  /** Already resolved — no `$item` / `$state` ever leaves the browser. */
  params: Record<string, unknown>
  /** The record the button was pressed on, when there was one. */
  record: string | null
  /** The rows picked in a table, when the button acts on many. */
  records?: string[] | null
  /** One per press, kept across a retry of that same press. */
  idempotency_key: string
}

/** A receipt. A refusal is `ok: false` with a message to show, not an error. */
export type AppActionResult = {
  ok: boolean
  message: string
  run_id: string | null
  record: AppRecordOut | null
  /** One entry per picked row; empty for a press on a single record. */
  results?: { record: string; ok: boolean; message: string; run_id: string | null }[]
}

/** POST /api/v1/apps/{id}/actions — every button on an app goes through here. */
export async function runAppAction(appId: string, body: AppActionRequest): Promise<AppActionResult> {
  return apiPost<AppActionResult>(`/api/v1/apps/${appId}/actions`, body)
}

/** One note on a record. `mine` says whether this viewer may delete it. */
export type RecordComment = { id: string; body: string; at: string; by: string | null; mine: boolean }

/** GET /api/v1/apps/{id}/records/{ref}/comments — the thread, oldest first. */
export async function getRecordComments(
  appId: string,
  ref: string,
  sectionId: string,
): Promise<{ comments: RecordComment[] }> {
  return apiGet(`/api/v1/apps/${appId}/records/${encodeURIComponent(ref)}/comments`, {
    params: { section: sectionId },
  })
}

/** POST the same path — one note, from whoever is signed in. */
export async function addRecordComment(
  appId: string,
  ref: string,
  sectionId: string,
  body: string,
): Promise<RecordComment> {
  return apiPost(`/api/v1/apps/${appId}/records/${encodeURIComponent(ref)}/comments`, { body }, {
    params: { section: sectionId },
  })
}

/** DELETE /api/v1/apps/{id}/comments/{commentId} — your own only. */
export async function deleteRecordComment(appId: string, commentId: string): Promise<void> {
  await apiDelete(`/api/v1/apps/${appId}/comments/${commentId}`)
}
