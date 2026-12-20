"use client"

import { useEffect, useMemo, useRef, useState } from "react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useMutation, useQueries, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  ExternalLink,
  Info,
  Pencil,
  Pin,
  Plus,
  RotateCcw,
  Sparkles,
  TriangleAlert,
} from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { getAppSession } from "@/lib/api/conversations"
import { seedChat } from "@/features/conversation"
import { nanoid } from "nanoid"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import { Spinner } from "@/components/ui/spinner"
import { type Step } from "@/features/apps/app-flow"
import { AppOverviewHeader, AppOverviewParts } from "@/features/apps/app-overview"
import { HistorySection, type Selection } from "@/features/apps/app-page/side-panels"
import { AddPart } from "@/features/apps/app-page/add-part"
import { InboxPanel, useInboxCount } from "@/features/apps/app-page/inbox"
import { ListOnMarketplaceDialog } from "@/features/apps/list-on-marketplace"
import {
  getAppSetup,
  getAppView,
  listAppVersions,
  pinApp,
  publishApp,
  restoreAppVersion,
  type AppPublish,
  type SetupSection,
} from "@/lib/api/apps"
import { columnsOf, stagesOf } from "@/features/apps/gallery-preview"
import { useApps, useMe } from "@/lib/hooks/queries"
import { getReadiness, getVersionJson, getWorkflow, listWorkflows } from "@/lib/api/workflows"
import { appUrl } from "@/lib/app-urls"
import { cn } from "@/lib/utils"
import type { WorkflowJson } from "@/lib/sdk/contract/workflow-json"

/**
 * An app's own page: what it is made of, what it still needs, and what it used
 * to look like.
 *
 * The same description the marketplace listing shows, plus the two things only
 * an owner gets — editing, and the version rail. It is not a second design:
 * `AppOverview`'s parts renderer draws the sections either way, so a section
 * cannot look like two different things depending on which screen you reached
 * it from.
 *
 * Editing always produces a DRAFT, because that is how the workflow layer
 * underneath works: a section's workflow keeps its live version running while
 * its draft is edited. So the app's "unpublished changes" is not a state stored
 * anywhere — it is the union of its sections' workflow drafts, which cannot
 * drift from the truth.
 */
export function AppPage({ appId }: { appId: string }) {
  const router = useRouter()
  const [openingChat, setOpeningChat] = useState(false)
  const inboxCount = useInboxCount(appId)
  /** Open the app's ONE chat, optionally with a line already in the box.
   *  Resume, never spawn: the conversation the user was having comes back. */
  const openAppChat = (seed?: string) => {
    if (openingChat) return
    setOpeningChat(true)
    getAppSession(appId)
      .then((session) => {
        if (seed) seedChat(session.id, [{ id: nanoid(), role: "user", content: seed }])
        router.push(`/chat/${session.id}`)
      })
      .catch(() => {
        toast.error("Couldn't open the builder. Please try again.")
        setOpeningChat(false)
      })
  }
  const queryClient = useQueryClient()
  const [selected, setSelected] = useState<Selection>({ kind: "draft" })
  const [result, setResult] = useState<AppPublish | null>(null)
  const [listing, setListing] = useState(false)
  /** Set when THIS page completed an install that was waiting on an account —
   *  see the effect further down. Declared here because the publish mutation
   *  words its toast differently depending on it. */
  const finishing = useRef(false)

  /** Arrived from the apps table's "Publish to marketplace" — open the dialog
   *  rather than making them hunt for the button they just asked for. */
  const searchParams = useSearchParams()
  useEffect(() => {
    if (searchParams.get("list") === "1") setListing(true)
  }, [searchParams])
  const [historyOpen, setHistoryOpen] = useState(true)

  const apps = useApps()
  const app = apps.data?.find((row) => row.id === appId)
  const me = useMe()

  const sections = useQuery({
    queryKey: ["apps", appId, "setup"],
    queryFn: () => getAppSetup(appId),
    staleTime: 10_000,
  })
  /**
   * The app as it renders — every section with its spec and its stage tiles.
   *
   * The same payload the marketplace listing reads for a public app, so this
   * page can show the SAME "Tracks" and "Shows" lines rather than a thinner
   * description of the same sections. It was the last real difference between
   * the two screens.
   */
  const view = useQuery({
    queryKey: ["apps", appId, "view"],
    queryFn: () => getAppView(appId),
    staleTime: 30_000,
  })

  const versions = useQuery({
    queryKey: ["apps", appId, "versions"],
    queryFn: () => listAppVersions(appId),
    staleTime: 15_000,
  })

  // One request for the account's workflows: it answers both "what does this
  // part touch" (providers) and "does it carry unpublished changes" (badge),
  // for every section at once.
  const workflows = useQuery({
    queryKey: ["workflows", "for-app"],
    queryFn: () => listWorkflows({ limit: 100 }),
    staleTime: 30_000,
  })
  const workflowOf = (id: string | null) =>
    workflows.data?.items.find((row) => row.id === id)

  const rows = useMemo(() => sections.data ?? [], [sections.data])

  // The steps each part will run, read from its workflow's own live or draft
  // version — the same source the create wizard reads, so the pipelines match.
  const steps = useQueries({
    queries: rows.map((section) => ({
      queryKey: ["workflows", section.workflow_id, "steps", selected.kind],
      queryFn: async () => {
        if (!section.workflow_id) return [] as Step[]
        const workflow = await getWorkflow(section.workflow_id)
        // Looking at the draft shows the draft's steps; looking at live shows
        // what is running. Anything else would describe one and label it the
        // other.
        const versionId =
          selected.kind === "draft"
            ? (workflow.draft_version_id ?? workflow.active_version_id)
            : workflow.active_version_id
        if (!versionId) return [] as Step[]
        const document = (await getVersionJson(
          section.workflow_id,
          versionId,
        )) as unknown as WorkflowJson
        return (document.steps ?? []).map((step, index) => {
          const ref = String(step.capabilityRef ?? "")
          return {
            key: String(step.id ?? index),
            label: String(step.name ?? ref) || `Step ${index + 1}`,
            provider: ref.startsWith("connector.") ? ref.split(".")[1] : null,
          }
        })
      },
      staleTime: 60_000,
    })),
  })

  const readiness = useQueries({
    queries: rows
      .filter((row) => row.workflow_id)
      .map((row) => ({
        queryKey: ["workflows", row.workflow_id, "readiness"],
        queryFn: () => getReadiness(row.workflow_id!),
        staleTime: 15_000,
      })),
  })

  const pin = useMutation({
    mutationFn: (next: boolean) => pinApp(appId, next),
    onSuccess: (_data, next) => {
      void queryClient.invalidateQueries({ queryKey: ["apps"] })
      toast.success(next ? "Pinned to the sidebar" : "Removed from the sidebar")
    },
    onError: (error: Error) => toast.error(error.message || "Couldn't pin this app"),
  })

  const publish = useMutation({
    mutationFn: () => publishApp(appId),
    onSuccess: async (data) => {
      setResult(data)
      // The same endpoint serves two situations, so the words follow the one it
      // was: finishing an install that was waiting on an account, or pushing
      // edits into something already running.
      if (data.live) {
        toast.success(finishing.current ? `${app?.name ?? "This app"} is on` : "Your changes are live")
      } else if (data.outstanding.length === 0) {
        toast.error("Some parts couldn't be switched on")
      }
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
    },
    onError: () => toast.error("Couldn't publish those changes"),
  })

  const restore = useMutation({
    mutationFn: (version: number) => restoreAppVersion(appId, version),
    onSuccess: async (data) => {
      await queryClient.invalidateQueries({ queryKey: ["apps", appId] })
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
      setSelected({ kind: "draft" })
      if (data.workflows_moved_on.length > 0) {
        toast.warning(
          `Restored. ${data.workflows_moved_on.join(", ")} changed since — their steps were left alone.`,
        )
      } else {
        toast.success(`Restored version ${data.version}`)
      }
    },
    onError: (error: Error) => toast.error(error.message || "Couldn't restore that"),
  })


  const published = new Map(result?.sections.map((row) => [row.section_id, row]))
  const stateOf = (section: SetupSection) => {
    const workflow = workflowOf(section.workflow_id)
    const live = published.get(section.section_id)?.live ?? section.is_live
    if (!live) return "never_on" as const
    return workflow?.badge === "live_editing" ? ("editing" as const) : ("live" as const)
  }
  const editingCount = rows.filter((row) => stateOf(row) === "editing").length
  /**
   * Parts that have never run at all.
   *
   * Publish used to be offered ONLY for edits to already-live parts, so an app
   * whose parts had never been switched on had no way to switch them on: the
   * page showed "Open app" for an app where nothing was running, and
   * `POST /apps/{id}/publish` — the one endpoint that would have done it — was
   * unreachable from the UI. Activating an app is not publishing it; its
   * workflows are still drafts afterwards.
   */
  const neverOnCount = rows.filter((row) => stateOf(row) === "never_on").length
  const toPublish = editingCount + neverOnCount
  const liveVersion = app?.version ?? null
  const viewing = selected.kind === "version" ? selected.version : null

  /** The app in the shape both the marketplace listing and the wizard's review
   *  already speak — so all three draw the same parts the same way. */
  const overviewApp = {
    id: appId,
    name: app?.name ?? "",
    description: app?.description ?? null,
    icon: app?.icon,
    accent: app?.accent,
    parts: rows.map((section, index) => {
      const state = stateOf(section)
      const designed = view.data?.sections.find((row) => row.id === section.section_id)
      return {
        key: section.section_id,
        name: section.name,
        steps: steps[index]?.data ?? [],
        kind: workflowOf(section.workflow_id)?.kind,
        providers: workflowOf(section.workflow_id)?.providers ?? [],
        stages: designed ? stagesOf(designed) : [],
        columns: designed ? columnsOf(designed.spec) : [],
        status: {
          label:
            state === "live"
              ? "Live"
              : state === "editing"
                ? "Live · editing"
                : "Never switched on",
          tone: state === "live" ? ("ok" as const) : ("warn" as const),
        },
      }
    }),
  }

  // Accounts, deduped across parts — two sections on Tally is one thing to
  // connect, and saying which parts want it is what makes the row worth reading.
  const accounts = new Map<string, { label: string; used: string[]; connected: boolean }>()
  rows
    .filter((row) => row.workflow_id)
    .forEach((section, index) => {
      for (const connection of readiness[index]?.data?.connections ?? []) {
        const slug = connection.provider_ref.split(":").pop() ?? connection.provider_ref
        const entry = accounts.get(slug) ?? {
          label: connection.label,
          used: [],
          connected: connection.connected,
        }
        entry.connected = entry.connected && connection.connected
        if (!entry.used.includes(section.name)) entry.used.push(section.name)
        accounts.set(slug, entry)
      }
    })
  const toConnect = [...accounts.entries()].filter(([, entry]) => !entry.connected)

  /**
   * Finish an install that could not finish itself.
   *
   * The wizard publishes on Done; when an account was missing, publish comes
   * back short and those parts stay off. The user then connects the account —
   * and at that point nothing more should be asked of them, because switching it
   * on is what they already pressed. So this completes it: parts still off,
   * nothing left to connect, readiness actually loaded.
   *
   * Once per visit (`finishing`), and never while an old version is on screen —
   * publishing what you are only looking at would be a nasty surprise. The
   * server skips whatever is already live, so it cannot disturb a running part.
   */
  useEffect(() => {
    if (finishing.current || viewing !== null) return
    if (neverOnCount === 0 || toConnect.length > 0) return
    // Every part must have answered, or "nothing to connect" is just "not loaded".
    if (readiness.length === 0 || readiness.some((query) => !query.data)) return
    finishing.current = true
    publish.mutate()
  }, [neverOnCount, toConnect.length, readiness, viewing, publish])

  if (sections.isLoading || apps.isLoading) {
    return <p className="px-6 py-8 text-sm text-on-surface-variant">Loading…</p>
  }

  return (
    <div className="mx-auto flex w-full max-w-6xl flex-col gap-5 px-6 py-8">
      <div>
        <h1 className="truncate text-title-lg text-on-surface">{app?.name ?? "App"}</h1>
      </div>

      {/* History is its own SECTION beside the app, not a column the app pays
          for: minimised, it becomes a strip and the description takes the full
          width back. */}
      <div
        className={cn(
          "grid gap-5",
          historyOpen
            ? "lg:grid-cols-[minmax(0,1fr)_300px]"
            : "lg:grid-cols-[minmax(0,1fr)_44px]",
        )}
      >
        <div className="flex min-w-0 flex-col gap-5">
          {/* The SAME header the marketplace listing and the wizard's last step
              draw. View mode here is literally view mode there — one component, so
              an app cannot look like two different things depending on which screen
              you reached it from. */}
          {/* Always view mode. Editing happens in the create/install flow —
              the same five steps, seeded with this app — so there is exactly
              one place that knows how to change an app, and this page cannot
              drift from it. */}
          <AppOverviewHeader
            app={overviewApp}
            mode="view"
            action={
              // An older version offers only Restore: there is nothing to edit
              // in something that already happened.
              viewing !== null && viewing !== liveVersion ? (
                <Button onClick={() => restore.mutate(viewing)} disabled={restore.isPending}>
                  {restore.isPending ? (
                    <Spinner />
                  ) : (
                    <RotateCcw />
                  )}
                  Restore this version
                </Button>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  {/* Edit belongs to whatever is CURRENT: your draft when one
                      exists, the live version when it does not. Editing an old
                      version is not a thing — restoring it is. */}
                  {/* The app's builder is its chat: an app-scoped conversation
                      bound to this app, where Lavanya adds and changes parts.
                      The create wizard it used to open reads a LOCAL draft and
                      knew nothing about the parts already built here. */}
                  <Button
                    variant={toPublish > 0 ? "outline" : "default"}
                    disabled={openingChat}
                    onClick={() => openAppChat()}
                  >
                    {openingChat ? <Spinner /> : <Pencil />}
                    Edit with Lavanya
                  </Button>
                  {/* No "switch it on" button. Finishing the wizard already
                      publishes, and when it could not — an account was not
                      connected yet — this page finishes the job itself as soon as
                      the last connection lands. A button for that would be asking
                      the user to press something to complete an act they already
                      asked for.

                      "Publish changes" survives because it is a different act:
                      pushing edits into an automation that is already running
                      should be deliberate, never automatic. */}
                  {editingCount > 0 ? (
                    <Button onClick={() => publish.mutate()} disabled={publish.isPending}>
                      {publish.isPending ? <Spinner /> : null}
                      Publish changes
                    </Button>
                  ) : null}
                  {/* Opening stays available whenever ANY part is live. It used
                      to be the else-branch of the publish button, so adding one
                      new part to a running app hid the link to the app itself —
                      the parts that were live were still serving people. */}
                  {neverOnCount < rows.length ? (
                    <Button asChild variant={toPublish> 0 ? "ghost" : "outline"}>
                      <Link href={appUrl(app?.slug ?? "")}>
                        Open app
                        <ExternalLink />
                      </Link>
                    </Button>
                  ) : null}
                  {/* Marketplace listing is deliberately absent for now: the
                      gallery/install side is not ready to be offered, and a
                      control that lists an app nobody can meaningfully install
                      is a promise we do not keep. The dialog and its API remain
                      — put this button back when the marketplace ships. */}
                </div>
              )
            }
            note={
              viewing !== null
                ? viewing === liveVersion
                  ? "This is what your team sees now."
                  : `How it looked at v${viewing}. Not what runs.`
                : editingCount > 0
                  ? `${editingCount} ${editingCount === 1 ? "section has" : "sections have"} unpublished changes.`
                  : neverOnCount > 0
                    ? `${neverOnCount} ${neverOnCount === 1 ? "part has" : "parts have"} never been switched on.`
                    : `Live · v${liveVersion}`
            }
          />

          {result?.outstanding.length ? (
            <div className="flex items-start gap-2 rounded-xl border border-amber-500/40 bg-amber-500/5 p-3 text-sm">
              <TriangleAlert className="mt-0.5 size-4 shrink-0 text-amber-500" />
              <span>
                Nothing was published: {result.outstanding.map((item) => item.question).join(" · ")}
              </span>
            </div>
          ) : null}

          {/* Offered the moment it becomes worth offering: an app that just went
              live is three clicks deep for the people who will now use it every
              day. Only while it is unpinned — a permanent banner is an advert. */}
          {app?.status === "active" && !app.pinned && viewing === null ? (
            <div className="flex flex-wrap items-center gap-3 rounded-xl border border-outline-variant bg-surface-container/50 p-3">
              <Pin className="size-4 shrink-0 text-on-surface-variant" />
              <span className="min-w-0 flex-1 text-sm text-on-surface">
                Put {app.name} in the sidebar so your team can open it directly.
              </span>
              <Button
 size="sm"
                variant="outline"
                onClick={() => pin.mutate(true)}
                disabled={pin.isPending}
              >
                {pin.isPending ? <Spinner /> : null}
                Add to sidebar
              </Button>
            </div>
          ) : null}

          {viewing !== null ? (
            <p className="flex items-start gap-2 rounded-xl border border-outline-variant bg-surface-container/50 p-3 text-xs text-on-surface-variant">
              <Info className="mt-0.5 size-3.5 shrink-0" />
              This is how the app looked then. Restoring puts these screens back; a workflow
              that has run since is left alone, and you will be told which.
            </p>
          ) : null}


          <AppOverviewParts app={overviewApp} mode="view" />

          {/* Adding a part belongs HERE, where the parts are. Picking a
              ready-made, a part you already built, or a single action is a
              choice, not a conversation — only "describe it" needs the chat.
              A single action (connector / agent) had no route in at all. */}
          {viewing === null ? (
            <AddPart
              appId={appId}
              disabled={openingChat}
              onBuildWithAI={() => openAppChat("Add another part to this app.")}
            />
          ) : null}

          {toConnect.length > 0 && viewing === null ? (
            <div className="flex flex-col divide-y divide-outline-variant/70 overflow-hidden rounded-xl border border-outline-variant bg-card">
              <div className="flex items-center gap-2 px-4 py-3">
                <TriangleAlert className="size-4 text-amber-500" />
                <span className="text-sm font-medium text-on-surface">Before these can run</span>
              </div>
              {toConnect.map(([slug, entry]) => (
                <div key={slug} className="flex items-center gap-3 px-4 py-3">
                  <span className="flex size-8 shrink-0 items-center justify-center rounded-lg border border-outline-variant bg-surface-container">
                    <ConnectorIcon connector={slug} size={15} />
                  </span>
                  <span className="flex min-w-0 flex-col">
                    <span className="truncate text-sm capitalize text-on-surface">
                      {entry.label}
                    </span>
                    <span className="truncate text-xs text-on-surface-variant">
                      used by {entry.used.join(", ")}
                    </span>
                  </span>
                  <Button asChild size="sm" variant="outline" className="ml-auto shrink-0">
                    <Link href={`/integrations?connect=${encodeURIComponent(slug)}`}>
                      Connect
                    </Link>
                  </Button>
                </div>
              ))}
            </div>
          ) : null}

        </div>

        {/* Anything the app has stopped on comes FIRST, above history: a parked
            approval is the one thing here that is still waiting on the reader,
            and burying it under paperwork is how it goes unnoticed for a day. */}
        {inboxCount > 0 ? (
          <section className="card-raised rounded-xl border border-outline-variant bg-card p-3">
            <header className="mb-2 flex items-center gap-2">
              <span className="ui-label">Needs you</span>
              <span className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-semibold text-primary">
                {inboxCount}
              </span>
              <span className="ml-auto text-xs text-on-surface-variant">
                nothing here has been sent
              </span>
            </header>
            <InboxPanel appId={appId} />
          </section>
        ) : null}

        {/* History and provenance sit BESIDE the app, not inside it: they are
            about it rather than part of it. Each folds on its own — on a narrow
            screen you want the app, not its paperwork. */}
        {app ? (
          <ListOnMarketplaceDialog app={app} open={listing} onOpenChange={setListing} />
        ) : null}

        <HistorySection
          appId={appId}
          versions={versions.data ?? []}
          liveVersion={liveVersion}
          hasDraft={editingCount > 0}
          draftSummary={`${editingCount} ${editingCount === 1 ? "section" : "sections"} · not published`}
          selected={selected}
          onSelect={setSelected}
          meId={me.data?.id}
          open={historyOpen}
          onToggle={() => setHistoryOpen((value) => !value)}
        />
      </div>
    </div>
  )
}


