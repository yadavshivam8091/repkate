"use client"

import { useEffect, useRef, useState } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"

import { Check, HelpCircle, PanelRightClose, PanelRightOpen } from "lucide-react"

import { AppGlyph } from "@/components/ui/app-glyph"
import { Button } from "@/components/ui/button"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import { Spinner } from "@/components/ui/spinner"
import { useAppDraft, type DraftPart } from "@/features/apps/create/draft"
import {
  statusOf,
  StepConfigure,
  StepConnect,
  StepName,
  StepParts,
  StepReview,
} from "@/features/apps/create/steps"
import { connectorUsage, stepsOf } from "@/features/apps/app-flow"
import {
  activateApp,
  addSection,
  createApp,
  getGallerySetup,
  installFromGallery,
  getAppSetup,
  listGallery,
  publishApp,
  removeSection,
  updateApp,
  type SectionDraft,
} from "@/lib/api/apps"
import { listWorkflows } from "@/lib/api/workflows"
import { useApps, useGallery } from "@/lib/hooks/queries"
import { APP_ACCENTS } from "@/lib/app-accent"
import { useConfirm } from "@/lib/hooks/use-confirm"
import { cn } from "@/lib/utils"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"

/**
 * Creating an app, five steps, one flow for both ways in.
 *
 * Building from scratch and cloning a marketplace app differ in exactly two
 * places: where the first two steps' answers come from (typed, or read off the
 * app being cloned), and which endpoint the last step calls. Everything between
 * — naming the parts, filling their blanks, connecting accounts, reviewing — is
 * the same screens on the same state, because it is the same work.
 *
 * Nothing is created until the last step. The draft therefore lives in
 * sessionStorage: connecting an account is an OAuth redirect, and without that
 * persistence a round trip to Google threw away four steps of answers.
 */

const STEPS = ["Name", "Choose", "Configure", "Connect", "Review"] as const

export function CreateAppWizard() {
  const router = useRouter()
  const searchParams = useSearchParams()
  const queryClient = useQueryClient()
  const cloneId = searchParams.get("clone")

  const { draft, patch, setDraft, clear, restored } = useAppDraft(APP_ACCENTS[0].value)

  // A default name, so the field is never empty and "just press Next" produces
  // something sane rather than "Untitled". Numbered off what you already have,
  // which is what a person would have typed anyway.
  const apps = useApps()
  useEffect(() => {
    if (!restored || cloneId || draft.name !== "" || draft.parts.length > 0) return
    if (!apps.data) return
    patch({ name: `App ${apps.data.length + 1}` })
  }, [restored, cloneId, draft.name, draft.parts.length, apps.data, patch])

  /**
   * Resuming: `?draft={id}` rebuilds the wizard from what is stored.
   *
   * This is the payoff of writing through on every step — the work is on the
   * server, so it can be picked up in another tab, on another machine, or
   * after the tab that started it is gone. The step is DERIVED from the state
   * rather than stored: nothing chosen means Choose, something unanswered
   * means Configure. A stored step number would go stale the moment anything
   * else changed the app.
   */
  const resumeId = searchParams.get("draft")
  /**
   * The app id in the URL when this page was OPENED, and whether we have
   * already placed the user for it.
   *
   * Captured once on mount, which is what makes this "arriving to edit" rather
   * than "moving around inside the wizard": step one's Continue rewrites the URL
   * with `?draft={id}`, and that must not be mistaken for a fresh arrival and
   * bounce someone back to Name straight after they left it.
   */
  const openedWith = useRef(searchParams.get("draft")).current
  const placed = useRef(false)
  const resumed = useQuery({
    queryKey: ["apps", resumeId, "setup"],
    queryFn: () => getAppSetup(resumeId!),
    enabled: Boolean(resumeId),
    staleTime: 10_000,
  })
  const resumedApp = apps.data?.find((row) => row.id === resumeId)
  const workflowsForResume = useQuery({
    queryKey: ["workflows", "for-app"],
    queryFn: () => listWorkflows({ limit: 100 }),
    staleTime: 30_000,
    enabled: Boolean(resumeId),
  })

  useEffect(() => {
    if (!restored || !resumeId || draft.appId === resumeId) return
    if (!resumedApp || !resumed.data) return
    const providersOf = (workflowId: string | null) =>
      workflowsForResume.data?.items.find((row) => row.id === workflowId)?.providers ?? []
    setDraft({
      version: 2,
      appId: resumeId,
      clone: null,
      name: resumedApp.name,
      description: resumedApp.description ?? "",
      accent: resumedApp.accent ?? APP_ACCENTS[0].value,
      icon: resumedApp.icon ?? null,
      parts: resumed.data.map((section) => ({
        key: section.section_id,
        sectionId: section.section_id,
        workflowId: section.workflow_id,
        name: section.name,
        // Already a real section, so it behaves like a workflow you own from
        // here: its plan was applied when it was created.
        source: { kind: "workflow" as const, id: section.workflow_id ?? "" },
        providers: providersOf(section.workflow_id),
        stepCount: null,
        stepLabels: [],
        operations: [],
        asks: [],
        values: {},
        configured: true,
      })),
      // Name, always. This used to derive a step from the state — Choose when
      // the app had no parts, Configure when it did — so pressing Edit dropped
      // you into the middle of a flow whose first question (what is it called?)
      // you had never been shown on this visit.
      step: 0,
    })
  }, [
    restored,
    resumeId,
    draft.appId,
    resumedApp,
    resumed.data,
    workflowsForResume.data,
    setDraft,
  ])

  // ── Cloning: the app's own details, read once and then editable ──────────
  const gallery = useGallery()
  const source = gallery.data?.find((row) => row.id === cloneId)
  const setup = useQuery({
    queryKey: ["apps", "gallery", cloneId, "setup"],
    queryFn: () => getGallerySetup(cloneId!),
    staleTime: Infinity,
    enabled: Boolean(cloneId),
  })

  useEffect(() => {
    // Seed once: after this the draft is the user's, and re-seeding would undo
    // their edits every time the query refetched.
    if (!restored || !cloneId || !source || !setup.data) return
    if (draft.clone?.appId === cloneId) return
    setDraft({
      version: 2,
      appId: null,
      clone: { appId: cloneId, appName: source.name },
      name: source.name,
      description: source.description ?? "",
      accent: source.accent ?? APP_ACCENTS[0].value,
      icon: source.icon ?? null,
      parts: setup.data.map((section) => {
        const steps = stepsOf((section.operations ?? []) as WorkflowOperation[])
        return {
          key: section.section_id,
          name: section.name,
          source: { kind: "gallery" as const, appId: cloneId, sectionId: section.section_id },
          providers: connectorUsage(steps).map((entry) => entry.provider),
          stepCount: steps.length || null,
          stepLabels: steps.map((step) => step.label),
          stages: [],
          columns: [],
          operations: (section.operations ?? []) as WorkflowOperation[],
          asks: (section.missing ?? []).filter(
            (item) => item.clarification_type !== "connection",
          ),
          values: {},
          error: section.error ?? null,
        }
      }),
      // Step ONE, like any other app. Cloning fills the answers in; it does
      // not skip the questions — landing mid-flow hid the name and the parts
      // you were about to accept, and made the two ways in feel like two
      // different products.
      step: 0,
    })
  }, [restored, cloneId, source, setup.data, draft.clone?.appId, setDraft])

  /**
   * Land on Name when opening an existing app to edit it.
   *
   * `sessionStorage` keeps the step so an OAuth round trip returns you to where
   * you were standing — but it also meant re-opening Edit put you back on
   * whatever step you last left, usually Review. The seeding effect above
   * cannot fix that on its own: it bails out when the stored draft is already
   * for this app, which is exactly the case that goes wrong.
   *
   * The OAuth return is the ONE case that keeps the stored step: it comes back
   * with `oauth_success=1`, and sending someone to Name after they connected an
   * account would throw away the reason they left.
   */
  useEffect(() => {
    if (!restored || !openedWith || placed.current) return
    placed.current = true
    if (searchParams.get("oauth_success") === "1") return
    if (draft.step !== 0) patch({ step: 0 })
  }, [restored, openedWith, draft.step, patch, searchParams])

  // A connection just came back from OAuth — the accounts list is stale.
  useEffect(() => {
    if (searchParams.get("oauth_success") !== "1") return
    void queryClient.invalidateQueries({ queryKey: ["integrations"] })
    toast.success(`${searchParams.get("connector") ?? "Account"} connected`)
    const url = new URL(window.location.href)
    url.searchParams.delete("oauth_success")
    url.searchParams.delete("connector")
    url.searchParams.delete("provider")
    window.history.replaceState({}, "", url.toString())
  }, [searchParams, queryClient])

  /**
   * Values folded into each part's own plan.
   *
   * Two key shapes, from the two places a blank comes from: `inputs.<name>` is
   * an input the source declared, and `<step_id>.<field>` is a required step
   * parameter the validator found. They land on different operations, and
   * everything else in the plan is passed through untouched — what gets applied
   * is the source's validated batch with answers in it, never a second batch.
   */
  const operationsFor = (part: (typeof draft.parts)[number]): WorkflowOperation[] => {
    const answered = Object.entries(part.values).filter(([, value]) => value.trim() !== "")
    if (answered.length === 0) return part.operations
    const withInputs = part.operations.map((operation) => {
      if (operation.op !== "set_workflow_input") return operation
      const value = part.values[`inputs.${operation.name}`]
      return value === undefined || value.trim() === "" ? operation : { ...operation, value }
    })
    return [
      ...withInputs,
      ...answered
        .filter(([key]) => !key.startsWith("inputs."))
        .map(([key, value]) => {
          const [stepId, ...rest] = key.split(".")
          return {
            op: "update_step_input" as const,
            step_id: stepId,
            set: { [rest.join(".")]: value },
          }
        }),
    ]
  }

  /** An app that is already live is being EDITED, not created — every change
   *  has been written as it was made, so the last step has nothing to do but
   *  take you back. */
  const editingLive = Boolean(draft.appId) && resumedApp?.status === "active"

  /**
   * Finishing an app switches it ON — activate, then publish, in one press.
   *
   * These are two acts on the server for a real reason (a workflow can only go
   * live once its accounts are connected), but that is the server's problem, not
   * something to make a person carry: "install" means "give me this working",
   * never "give me this, then go and find the other button".
   *
   * Publish is allowed to come back short. It returns what is still outstanding
   * — almost always an unconnected account — and the app's page lists those with
   * a Connect beside each, then finishes the job itself once the last one lands.
   */
  const finish = async (appId: string, name: string) => {
    const published = await publishApp(appId)
    return { id: appId, name, published }
  }

  const submit = useMutation({
    mutationFn: async () => {
      if (draft.appId) {
        // Activating an app that is already active is a no-op the server would
        // honour, but sending it says something untrue about what happened.
        if (editingLive) return { id: draft.appId, name: draft.name, published: null }
        const activated = await activateApp(draft.appId)
        return finish(activated.id, activated.name)
      }
      const usable = draft.parts.filter((part) => !part.error)

      if (draft.clone) {
        // Cloning copies the SOURCE's sections, so the endpoint takes their ids
        // and the answers keyed by them.
        const cloned = usable.filter((part) => part.source.kind === "gallery")
        const app = await installFromGallery(draft.clone.appId, {
          name: draft.name.trim() || draft.clone.appName,
          sections: cloned.map((part) => (part.source as { sectionId: string }).sectionId),
          operations: Object.fromEntries(
            cloned.map((part) => [
              (part.source as { sectionId: string }).sectionId,
              operationsFor(part),
            ]),
          ),
        })
        // Anything the user ADDED on top of the clone is not part of the source
        // app, so it lands as its own request afterwards.
        for (const part of usable.filter((entry) => entry.source.kind !== "gallery")) {
          await addSection(app.id, draftOf(part, operationsFor(part)))
        }
        return finish(app.id, app.name)
      }

      const created = await createApp({
        name: draft.name.trim(),
        description: draft.description.trim() || null,
        accent: draft.accent,
        icon: draft.icon,
        sections: usable.map((part) => draftOf(part, operationsFor(part))),
      })
      return finish(created.id, created.name)
    },
    onSuccess: async (app) => {
      clear()
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
      const waiting = app.published?.outstanding?.length ?? 0
      toast.success(
        editingLive
          ? `${app.name} updated`
          : app.published?.live
            ? `${app.name} is on`
            : waiting > 0
              ? `${app.name} ${draft.clone ? "installed" : "created"} — connect ${waiting === 1 ? "1 account" : `${waiting} accounts`} to switch it on`
              : `${app.name} ${draft.clone ? "installed" : "created"}`,
      )
      router.push(`/apps/${app.id}/setup`)
    },
    onError: (error: Error) =>
      toast.error(error.message || "Couldn't create this app"),
  })

  /**
   * A chosen part becomes a real section immediately — the workflow copy for
   * this app is made here.
   *
   * Adding one is a request, so it can fail; the part is only kept if it does
   * not. Removing one that never reached the server is purely local.
   */
  const addPart = async (part: DraftPart) => {
    if (!draft.appId) {
      patch({ parts: [...draft.parts, part] })
      return
    }
    try {
      const view = await addSection(draft.appId, draftOf(part, operationsFor(part)))
      const created = view.sections?.[view.sections.length - 1]
      patch({
        parts: [...draft.parts, { ...part, sectionId: created?.id ?? null }],
      })
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't add that")
    }
  }

  const removePart = async (key: string) => {
    const part = draft.parts.find((entry) => entry.key === key)
    patch({ parts: draft.parts.filter((entry) => entry.key !== key) })
    if (!draft.appId || !part?.sectionId) return
    try {
      await removeSection(draft.appId, part.sectionId)
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't remove that")
    }
  }

  const step = draft.step
  const goTo = (next: number) =>
    patch({ step: Math.max(0, Math.min(STEPS.length - 1, next)) })

  /**
   * Leaving step one CREATES the app.
   *
   * Building: an empty draft. Cloning: the install itself, as a draft — the
   * copy is what "install" means, and making it now is what lets the rest of
   * the wizard edit real sections instead of a plan in a tab. Either way
   * everything after this point is saved as it happens.
   */
  const start = useMutation({
    mutationFn: async () => {
      if (draft.appId) return draft.appId
      if (draft.clone) {
        const usable = draft.parts.filter((part) => !part.error)
        const app = await installFromGallery(draft.clone.appId, {
          name: draft.name.trim() || draft.clone.appName,
          draft: true,
          sections: usable.map((part) => (part.source as { sectionId: string }).sectionId),
          operations: Object.fromEntries(
            usable.map((part) => [
              (part.source as { sectionId: string }).sectionId,
              operationsFor(part),
            ]),
          ),
        })
        return app.id
      }
      const app = await createApp({
        name: draft.name.trim(),
        description: draft.description.trim() || null,
        accent: draft.accent,
        icon: draft.icon,
        draft: true,
        sections: [],
      })
      return app.id
    },
    onSuccess: async (appId) => {
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
      // The id goes in the URL as well as the draft: reload, or come back on
      // another machine, and this is what finds the work again.
      router.replace(`/apps/new?draft=${encodeURIComponent(appId)}`, { scroll: false })
      patch({ appId, step: 1 })
    },
    onError: (error: Error) => toast.error(error.message || "Couldn't start this app"),
  })

  /**
   * The app's own details, written through when it already exists.
   *
   * `createApp` sends them once, at the start, and after that step one was a
   * form that saved nothing: editing a live app's name, description, glyph or
   * colour updated local state, `editingLive` made the last step a no-op, and
   * the toast said "updated". The endpoint existed the whole time with no
   * client. Fired on LEAVING step one, so it is one request per visit rather
   * than one per keystroke.
   */
  const saveDetails = async () => {
    if (!draft.appId) return
    try {
      await updateApp(draft.appId, {
        name: draft.name.trim(),
        description: draft.description.trim() || null,
        icon: draft.icon,
        accent: draft.accent,
      })
      await queryClient.invalidateQueries({ queryKey: ["apps"] })
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Couldn't save those details")
    }
  }

  const go = (next: number) => {
    // Forward off step one is the moment it becomes real; everything else is
    // just moving between saved steps.
    if (next === 1 && step === 0 && !draft.appId) {
      start.mutate()
      return
    }
    if (step === 0 && next !== 0 && draft.appId) void saveDetails()
    goTo(next)
  }

  // Connect is only reachable once every part that CAN be configured has been.
  // Parts that cannot be set up at all are excluded rather than blocking
  // forever — the review step says they will be skipped.
  const unconfigured = draft.parts.filter((part) => statusOf(part) === "needs")
  const canLeave = [
    draft.name.trim().length > 0,
    draft.parts.length > 0,
    unconfigured.length === 0,
    true,
    true,
  ][step]

  const accounts = [...new Set(draft.parts.flatMap((part) => part.providers))]
  // Collapsed state is local, not in the draft: it is about this screen right
  // now, not about the app being built, and it should not survive into a
  // restored draft as a stale preference.
  const [railOpen, setRailOpen] = useState(true)
  const { confirm, dialog } = useConfirm()

  /**
   * Creating, with a word first if the name is already taken.
   *
   * The server no longer refuses a repeat name — only the URL has to be unique,
   * and a second copy of an app is a normal thing to want. But it is also a
   * common mistake ("did I already install this?"), so it asks once and then
   * gets out of the way.
   */
  const submitWithCheck = async () => {
    const clash = (apps.data ?? []).find(
      (row) =>
        row.id !== draft.appId &&
        row.name.trim().toLowerCase() === draft.name.trim().toLowerCase(),
    )
    if (clash) {
      const ok = await confirm({
        title: `You already have an app called "${clash.name}"`,
        description:
          "Installing again gives you a second, separate copy — they do not share anything. Rename this one first if you would rather tell them apart.",
        confirmLabel: draft.clone ? "Install anyway" : "Create anyway",
      })
      if (!ok) return
    }
    submit.mutate()
  }
  const loadingClone = Boolean(cloneId) && (gallery.isLoading || setup.isLoading)

  return (
    <div className="mx-auto flex w-full max-w-[1180px] flex-col gap-5 px-6 py-8">
      {dialog}
      <h1 className="truncate text-title-lg text-on-surface">
        {draft.clone ? `Install ${draft.clone.appName}` : "New app"}
      </h1>

      <Stepper current={step} onGo={go} />

      {loadingClone ? (
        <p className="py-12 text-center text-sm text-on-surface-variant">
          Reading {source?.name ?? "this app"}…
        </p>
      ) : step === 4 ? (
        /* Review takes the full page: the side panel's job was to keep the app
           in view while you worked, and here the app IS the work. */
        <StepReview
          draft={draft}
          onEdit={go}
          onBack={() => go(3)}
          editingLive={editingLive}
          onSubmit={() => void submitWithCheck()}
          submitting={submit.isPending}
          // Review edits the same draft the earlier steps do — renaming jumps
          // back to where names live rather than growing a second editor here.
          onRename={() => go(0)}
          onRemovePart={(key) =>
            patch({ parts: draft.parts.filter((part) => part.key !== key) })
          }
          onReorder={(from, to) => {
            const parts = [...draft.parts]
            const fromIndex = parts.findIndex((part) => part.key === from)
            const toIndex = parts.findIndex((part) => part.key === to)
            if (fromIndex < 0 || toIndex < 0) return
            const [moved] = parts.splice(fromIndex, 1)
            parts.splice(toIndex, 0, moved)
            patch({ parts })
          }}
        />
      ) : (
        <div
          className={cn(
            "grid gap-5",
            railOpen ? "lg:grid-cols-[minmax(0,1fr)_288px]" : "lg:grid-cols-[minmax(0,1fr)_44px]",
          )}
        >
          <div className="flex min-w-0 flex-col gap-5">
            <div className="rounded-xl border border-outline-variant bg-card p-5">
              {step === 0 ? <StepName draft={draft} patch={patch} /> : null}
              {step === 1 ? (
                <StepParts draft={draft} onAdd={addPart} onRemove={removePart} />
              ) : null}
              {step === 2 ? (
                <StepConfigure
                  draft={draft}
                  patch={patch}
                  appId={draft.appId}
                  onChooseMore={() => go(1)}
                  onRemove={removePart}
                />
              ) : null}
              {step === 3 ? <StepConnect draft={draft} patch={patch} /> : null}
            </div>

            <div className="flex items-center gap-3">
              {step > 0 ? (
                <Button variant="ghost" onClick={() => go(step - 1)}>
                  ‹ Back
                </Button>
              ) : null}
              {step === 2 && unconfigured.length > 0 ? (
                <span className="ml-auto text-xs text-amber-600 dark:text-amber-400">
                  {unconfigured.length} still to configure
                </span>
              ) : null}
              <Button
 className={step === 2 && unconfigured.length> 0 ? "" : "ml-auto"}
                // Leaving step one CREATES the app, so this button is a write.
                // Undisabled, two quick clicks made two apps — the server
                // rightly gives the second its own slug, so you end up with
                // "App 8" twice and no idea why.
                disabled={!canLeave || start.isPending}
                onClick={() => go(step + 1)}
              >
                {start.isPending ? <Spinner /> : null}
                {start.isPending ? "Saving…" : `Next: ${STEPS[step + 1]}`}
              </Button>
            </div>
          </div>

          {/* The app so far — present on every working step, so you always know
              what you are building rather than what you are answering. */}
          {!railOpen ? (
            <button
              type="button"
              onClick={() => setRailOpen(true)}
              title="Show your app and help"
              className="hidden h-fit flex-col items-center gap-2 rounded-xl border border-outline-variant bg-card px-2 py-3 text-on-surface-variant transition-colors hover:text-on-surface lg:sticky lg:top-20 lg:flex"
            >
              <PanelRightOpen className="size-4" />
              <span className="text-[10px] [writing-mode:vertical-rl]">Your app · help</span>
            </button>
          ) : (
          <aside className="flex h-fit flex-col gap-3 rounded-xl border border-outline-variant bg-card p-4 lg:sticky lg:top-20">
            <div className="flex items-center gap-2">
              <span className="ui-label">Your app</span>
              <button
                type="button"
                onClick={() => setRailOpen(false)}
                title="Minimise"
                className="ml-auto text-on-surface-variant transition-colors hover:text-on-surface"
              >
                <PanelRightClose className="size-4" />
                <span className="sr-only">Minimise this panel</span>
              </button>
            </div>
            <div className="flex items-center gap-2.5">
              <AppGlyph app={{ id: "draft", ...draft }} size="md" />
              <span className="min-w-0">
                <span className="block truncate text-sm font-medium text-on-surface">
                  {draft.name.trim() || "Unnamed app"}
                </span>
                <span className="block text-xs text-on-surface-variant">
                  {draft.parts.length === 0
                    ? "no parts yet"
                    : `${draft.parts.length} ${draft.parts.length === 1 ? "part" : "parts"}`}
                </span>
              </span>
            </div>

            {draft.parts.length > 0 ? (
              <ol className="flex flex-col gap-1 border-t border-outline-variant/60 pt-3">
                {draft.parts.map((part, index) => (
                  <li
                    key={part.key}
                    className="flex items-center gap-2 text-xs text-on-surface-variant"
                  >
                    <span className="flex size-4 shrink-0 items-center justify-center rounded-full bg-surface-container text-[9px]">
                      {index + 1}
                    </span>
                    <span className="truncate">{part.name}</span>
                  </li>
                ))}
              </ol>
            ) : null}

            {accounts.length > 0 ? (
              <div className="flex flex-col gap-1.5 border-t border-outline-variant/60 pt-3">
                <span className="ui-label">Accounts it will need</span>
                <div className="flex flex-wrap items-center gap-1.5">
                  {accounts.map((slug) => (
                    <span
                      key={slug}
                      title={slug}
                      className="flex size-6 items-center justify-center rounded-md border border-outline-variant bg-surface-container"
                    >
                      <ConnectorIcon connector={slug} size={11} />
                    </span>
                  ))}
                </div>
              </div>
            ) : null}

            <p className="border-t border-outline-variant/60 pt-3 text-xs text-on-surface-variant">
              {draft.clone
                ? "Your own copy — changes here never touch the original."
                : "Nothing is created until the last step."}
            </p>

            {/* Help lives in the SAME card, below the app. Two floating panels
                read as two unrelated widgets; one panel with ruled sections
                reads as the rail. It folds away with everything else. */}
            <div className="flex flex-col gap-2 border-t border-outline-variant/60 pt-3">
              <div className="flex items-center gap-1.5">
                <HelpCircle className="size-3.5 text-on-surface-variant" />
                <span className="ui-label">What is an app?</span>
              </div>
              <p className="text-xs leading-relaxed text-on-surface-variant">
                A place your team opens to get one job done. The automations behind it stay
                out of sight — they see the job, not the wiring.
              </p>
              <ul className="flex flex-col gap-1.5 pt-1">
                {[
                  ["Choose the parts", "Your own workflows, or a template we build for you."],
                  ["Set them up", "Name each one and fill in what it asks for."],
                  ["Switch it on", "Connect the accounts it needs — nothing runs before that."],
                ].map(([title, body]) => (
                  <li key={title} className="flex flex-col">
                    <span className="text-xs font-medium text-on-surface">{title}</span>
                    <span className="text-xs leading-relaxed text-on-surface-variant">
                      {body}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          </aside>
          )}
        </div>
      )}
    </div>
  )
}

/**
 * Where you are, as numbered stops on one line.
 *
 * Done steps carry a tick and stay clickable; the one you are on is filled;
 * the rest are inert, because a step ahead may depend on answers not given
 * yet. Two stacked bar rows said the same thing with less meaning.
 */
function Stepper({ current, onGo }: { current: number; onGo: (step: number) => void }) {
  return (
    <ol className="flex items-center gap-1">
      {STEPS.map((label, index) => {
        const done = index < current
        const active = index === current
        return (
          <li key={label} className="flex flex-1 items-center gap-1">
            <button
              type="button"
              disabled={index > current}
              onClick={() => onGo(index)}
              className={cn(
                "group flex min-w-0 items-center gap-2 rounded-full py-1 pl-1 pr-2.5 transition-colors",
                index <= current ? "hover:bg-surface-container" : "cursor-default",
              )}
            >
              <span
                className={cn(
                  "flex size-6 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold transition-colors",
                  active
                    ? "bg-primary text-primary-foreground"
                    : done
                      ? "bg-emerald-500 text-white"
                      : "bg-surface-container-high text-on-surface-variant",
                )}
              >
                {done ? <Check className="size-3.5" /> : index + 1}
              </span>
              <span
                className={cn(
                  // Size unchanged; only the colour. A step you have not
                  // reached is still information, and half-opacity grey on grey
                  // was not legible at all.
                  "truncate text-xs transition-colors",
                  active || done ? "font-medium text-on-surface" : "text-on-surface-variant",
                )}
              >
                {label}
              </span>
            </button>
            {index < STEPS.length - 1 ? (
              <span
                className={cn(
                  "h-0.5 flex-1 rounded-full transition-colors",
                  index < current ? "bg-emerald-500" : "bg-outline",
                )}
              />
            ) : null}
          </li>
        )
      })}
    </ol>
  )
}

/** One part, as the create and add-part endpoints want it. */
function draftOf(
  part: { name: string; source: { kind: string; id?: string } },
  operations: WorkflowOperation[],
): SectionDraft {
  const name = part.name.trim() || "Section"
  return part.source.kind === "workflow"
    ? { name, workflow_id: part.source.id }
    : { name, template_id: part.source.id, operations }
}
