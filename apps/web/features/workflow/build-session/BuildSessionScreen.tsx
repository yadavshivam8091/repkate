"use client";

import { PROGRESS_LABELS } from "@/lib/sdk/contract/agui";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { toast } from "sonner";
import {
  ArrowLeft,
  Loader2,
  PanelLeftOpen,
  Play,
  Rocket,
  Save,
} from "lucide-react";
import { useTranslations } from "next-intl";

import { workflowKind, type WorkflowJson } from "@/lib/sdk/contract/workflow-json";
import {
  PublishConfirmDialog,
  type PublishRequest,
} from "../publish/publish-confirm-dialog";
import {
  getReadiness,
  getWorkflow,
  streamDeploy,
  triggerRun,
  type DeployFrame,
  type ReadinessOut,
} from "@/lib/api/workflows";
import { listSchedules, type Schedule } from "@/lib/api/schedules";
import { listApps } from "@/lib/api/apps";
import { useWorkflowDraft } from "@/features/workflow/use-workflow-draft";
import { ChatWelcome } from "@/features/conversation/components/chat-welcome";
import { getWorkflowSession } from "@/lib/api/conversations";
import type { Placement } from "./authoring";
import type { WorkflowOperation } from "@/lib/api/workflow-operations";
import { readinessKey } from "@/lib/hooks/queries";
import { InspectorSheet } from "./inspector-sheet";
import { usePendingEdits, PendingEditsProvider } from "./use-pending-edits";
import { AssistantChatPane } from "@/features/conversation/assistant-ui/chat-pane";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useSidebar } from "@/components/ui/sidebar";
import {
  ResizableHandle,
  ResizablePanel,
  ResizablePanelGroup,
} from "@/components/ui/resizable";
import type { ImperativePanelHandle } from "react-resizable-panels";
import { forgetBaseVersion } from "./authoring";
import { FlowPane } from "./flow-pane";
import { AgentStage, type AgentCard } from "./agent-stage";
import { useBuildSessionChat } from "./use-build-session-chat";

/** What the publish button says while the server works through its steps. */
const DEPLOY_STEP_LABEL: Record<string, string> = {
  start: "Publishing…",
  validating: "Checking…",
  provisioning: "Provisioning…",
  scheduling: "Scheduling…",
  promoting: "Going live…",
};

/**
 * What a canvas shows before anything exists: no steps, so the graph draws its
 * start node and nothing else. The ids are blank on purpose — this document is
 * never saved and never sent; the first palette click creates the real one.
 */
const EMPTY_CANVAS: WorkflowJson = {
  // The same strings the server stamps on a real document, so nothing downstream
  // has to special-case this one.
  schemaVersion: "workflow.v1",
  workflowId: "",
  version: "1.0",
  steps: [],
  triggers: [],
}

export function BuildSessionScreen({ sessionId }: { sessionId: string }) {
  const t = useTranslations("buildSession");
  const { setOpen } = useSidebar();
  const router = useRouter();

  // `refreshWorkflowIdentity` (defined below) needs `workflowId`, which is this
  // hook's OWN return value — a stable indirection breaks that cycle. This is
  // the real "turn ended" signal (fired from useChatStream exactly when the
  // AG-UI stream closes, see use-build-session-chat.ts's onFinish), not a
  // derived streaming-boolean transition.
  const queryClient = useQueryClient();
  const refreshWorkflowIdentityRef = useRef<() => void>(() => {});
  const onTurnEnd = useCallback(() => refreshWorkflowIdentityRef.current(), []);

  // Session-first: the route id IS the conversation session. `workflowId` comes
  // from the session record (set once it's bound to a workflow) — NOT from the
  // URL. It's null on a fresh chat and becomes set after composition binds.
  const {
    chat,
    workflowId,
    appId,
    sessionError,
    compositionStarted,
  } = useBuildSessionChat(sessionId, { onTurnEnd });
  // A piece being built FOR an app (the "Set this up" hop) carries `app_id` on
  // its session — metadata for the way back, never a mode. The app's own row
  // names the link; same ["apps"] key the apps screens use, and never fetched
  // on plain sessions.
  const { data: appRows } = useQuery({
    queryKey: ["apps"],
    queryFn: listApps,
    staleTime: 30_000,
    enabled: appId !== null,
  });
  const app = appRows?.find((row) => row.id === appId) ?? null;
  const { data: draft } = useWorkflowDraft(workflowId, chat.openPanel?.version_id);
  const {
    messages,
    progress,
    suggestions,
    working,
    streaming,
    error: chatError,
    send: sendChat,
  } = chat;

  // v1 streams no workflow document (no STATE_SNAPSHOT) — the draft comes from
  // the fetched record, refetched once a turn ends (see the effect below). This
  // is the SAVED base; hands-on edits sit in a client buffer on top of it and
  // persist only on Save (see `usePendingEdits`).
  const baseWorkflow = Array.isArray(draft?.workflow?.steps) ? draft.workflow : null;
  // Set once bindSession/refreshWorkflowIdentity exist (both defined below), so
  // the buffer can bind a just-created workflow and re-read the saved draft.
  const onPendingSavedRef = useRef<(id: string | null) => void>(() => {});
  const pending = usePendingEdits(
    baseWorkflow ?? EMPTY_CANVAS,
    workflowId,
    (id) => onPendingSavedRef.current(id),
    // The session id lives in the URL, so it survives a reload — the buffer is
    // mirrored under it in localStorage and recovered when the page reopens.
    sessionId,
  );
  // What the canvas and inspector render: the base with the buffer applied. Null
  // only for a fresh session with nothing saved and nothing pending, so chat
  // mode keeps its "answer in the chat" placeholder rather than a bare canvas.
  const workflow = baseWorkflow || pending.dirty ? pending.doc : null;
  /** Which centre this builder draws. An agent workflow has no steps to draw —
   *  only the CENTRE swaps: the chat pane and the right sheet are the same ones
   *  either way. */
  const isAgent = workflowKind(workflow) === "agent_workflow";

  // What the last PERSISTED write touched. Your buffered edits don't move the
  // base, so this fires only when the server draft changes — a chat turn landing
  // Lavanya's work, or your own Save — and those nodes glow for a few seconds:
  // "she edited it" is visible on the document, not only in her reply.
  const [highlightIds, setHighlightIds] = useState<ReadonlySet<string>>(
    () => new Set(),
  );
  const prevBaseRef = useRef<WorkflowJson | null>(null);
  useEffect(() => {
    const prev = prevBaseRef.current;
    prevBaseRef.current = baseWorkflow;
    if (!baseWorkflow || !prev) return;
    const before = new Map(
      prev.steps.map((s) => [s.id, JSON.stringify(s.input ?? {})]),
    );
    const changed = baseWorkflow.steps
      .filter(
        (s) =>
          !before.has(s.id) || before.get(s.id) !== JSON.stringify(s.input ?? {}),
      )
      .map((s) => s.id);
    if (changed.length === 0) return;
    setHighlightIds(new Set(changed));
    const timer = setTimeout(() => setHighlightIds(new Set()), 4000);
    return () => clearTimeout(timer);
  }, [baseWorkflow]);

  const [readiness, setReadiness] = useState<ReadinessOut | null>(null);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [tab, setTab] = useState("flow");
  /** "Start on a blank canvas" arrives as `?mode=canvas`: skip the welcome
   *  question and open the split straight away. The old three-way mode switch is
   *  gone — there are no modes, only the one document and two ways to change it
   *  (tell Lavanya, or touch the canvas). */
  const searchParams = useSearchParams();
  const canvasRequested = searchParams.get("mode") === "canvas";
  /** How they were describing it on the way in — a person who chose Talk there
   *  should still be talking here. Read once; the composer owns it after that. */
  const requestedInput = searchParams.get("input");
  const initialComposerMode =
    requestedInput === "talk" || requestedInput === "show" ? requestedInput : "chat";
  /** The node whose fields the right sheet is showing. Shared state, because
   *  selection is a fact about the document being edited, not about a pane. */
  const [selectedStepId, setSelectedStepId] = useState<string | null>(null);
  /** The trigger picker is open, in the same right sheet. */
  const [editingTrigger, setEditingTrigger] = useState(false);
  /** Which row of the agent stage the right sheet is open on. Its own state
   *  rather than a third meaning for `selectedStepId`: an agent workflow has no
   *  steps, and overloading the step selection would make every consumer ask
   *  which kind of id it was holding. */
  const [agentCard, setAgentCard] = useState<AgentCard | null>(null);
  /** Adding a step: where the new one goes. Set by any `+` on the canvas (or
   *  "add after" in the inspector); opens the connector→action panel in the
   *  right sheet. `placement: null` means the end of the flow. */
  const [addTarget, setAddTarget] = useState<{ placement: Placement } | null>(null);
  /** The Lavanya panel can be hidden entirely — the canvas then gets the whole
   *  screen, which is what you want while arranging rather than authoring. */
  const [panelOpen, setPanelOpen] = useState(true);
  const panelRef = useRef<ImperativePanelHandle>(null);
  const [workflowNameDraft, setWorkflowNameDraft] = useState("");

  // Focused build mode: collapse the left nav to its icon rail (user can re-expand).
  useEffect(() => {
    setOpen(false);
  }, [setOpen]);

  // The backend catalog joins workflow policy with account connection state.
  // UI consumers render these decisions and never infer provider aliases or gates.
  const connectionRequirements = useMemo(
    () => readiness?.connections ?? [],
    [readiness?.connections],
  );
  const setupRequirementRefs = useMemo(
    () =>
      new Set(
        connectionRequirements
          .filter((connection) => connection.needs_connection)
          .flatMap((connection) => connection.requirement_refs),
      ),
    [connectionRequirements],
  );

  // Re-check readiness whenever the composed workflow itself changes — not just
  // when workflowId first appears. workflowId is set immediately after the
  // orchestration `start` call resolves, well before the composer has actually
  // produced steps/requirements, so a readiness fetch gated on workflowId alone
  // runs against an empty draft, caches an empty `missing: []`, and then never
  // re-runs — silently hiding every later "connect X" prompt for the rest of
  // the session. `workflow` gets a new object identity on every STATE_SNAPSHOT,
  // so keying off it re-checks readiness each time composition adds steps.
  const refreshReadiness = useCallback(() => {
    if (!workflowId) return;
    // Through the CACHE, not past it. A bare `getReadiness()` here meant this
    // screen and the inspector sheet each fetched the same readiness on the same
    // render — three requests for one answer on a canvas with a node selected.
    // `fetchQuery` keeps the re-run-on-change behaviour above and lets everyone
    // else read the result.
    queryClient
      .fetchQuery({
        queryKey: readinessKey(workflowId),
        queryFn: () => getReadiness(workflowId),
        staleTime: 5_000,
      })
      .then(setReadiness)
      .catch(() => {});
  }, [workflowId, queryClient]);

  useEffect(() => {
    refreshReadiness();
  }, [refreshReadiness, workflow]);

  useEffect(() => {
    if (!workflowId) return;
    listSchedules()
      .then((items) => {
        setSchedules(items.filter((s) => s.workflow_id === workflowId));
      })
      .catch(() => {});
  }, [workflowId]);

  const [workflowBadge, setWorkflowBadge] = useState<string | null>(null);
  const [hasPendingDraft, setHasPendingDraft] = useState(false);
  const [running, setRunning] = useState(false);
  const [runDialogOpen, setRunDialogOpen] = useState(false);
  const [runInputValues, setRunInputValues] = useState<Record<string, string | boolean>>({});

  // v1 streams no workflow document (no STATE_SNAPSHOT), so a completed turn —
  // the real onTurnEnd signal wired above — is what tells us to refetch: an
  // authoring turn may have changed the draft (new steps, a rename, a schedule).
  const refreshWorkflowIdentity = useCallback(async () => {
    if (!workflowId) return;
    // The account's workflow LIST is now stale too — authoring just created or
    // changed one. Without this the dashboard keeps serving its cached
    // "zero workflows" answer and goes on showing the welcome screen after the
    // user has built their first workflow. Prefix key, so it also clears the
    // dashboard's `["workflows", "any"]` first-run probe.
    void queryClient.invalidateQueries({ queryKey: ["workflows"] });
    // The DOCUMENT, not just the badge. Keying the draft query on
    // `openPanel.version_id` alone meant it only refetched when the backend
    // happened to emit `open_panel` with a NEW version — an authoring turn that
    // didn't (a rename, an edit to an existing draft) left the canvas showing
    // the previous document with no way to notice.
    void queryClient.invalidateQueries({
      queryKey: ["workflow-draft", workflowId],
    });
    // A turn may have minted a new draft, so the version any later canvas edit
    // must branch from is no longer the one we last wrote.
    forgetBaseVersion(workflowId);
    try {
      const wf = await getWorkflow(workflowId);
      setWorkflowBadge(
        wf.badge ?? (wf.status === "active" ? "live" : wf.status) ?? null,
      );
      setHasPendingDraft(Boolean(wf.draft_version_id));
    } catch {
      // The stream remains the primary workflow state source; retry on the next turn.
    }
  }, [workflowId, queryClient]);
  refreshWorkflowIdentityRef.current = refreshWorkflowIdentity;

  /** ⌘\ / Ctrl+\ hides the panel — the canvas gets the whole screen without a
   *  second layout to maintain. Ignored while typing, or the shortcut would
   *  swallow a backslash. */
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "\\" || !(event.metaKey || event.ctrlKey)) return;
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, [contenteditable='true']")) return;
      event.preventDefault();
      setPanelOpen((open) => !open);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);


  /**
   * Point the screen at a workflow the canvas just created.
   *
   * `workflowId` here comes from the SESSION record, so a workflow created by an
   * add on an empty canvas is invisible until the two are bound — which is why
   * the first palette click looked like it did nothing at all. There is no bind
   * endpoint; `getWorkflowSession` get-or-creates the session for a workflow, so
   * we move to that session and keep the mode.
   */
  const bindSession = useCallback(
    async (createdWorkflowId: string) => {
      try {
        const bound = await getWorkflowSession(createdWorkflowId);
        if (bound.id !== sessionId) {
          router.replace(`/chat/${bound.id}?mode=canvas`);
          return;
        }
      } catch {
        // Fall through: if the session was already bound server-side, a refresh
        // is all this needed anyway.
      }
      void refreshWorkflowIdentity();
    },
    [sessionId, router, refreshWorkflowIdentity],
  );
  /**
   * The canvas's editing seam. Memoised, and not for tidiness: the canvas keys
   * its node computation on this, so a fresh object each render would recompute
   * the nodes, set them, re-render, and spin.
   */
  const authoring = useMemo(
    () => ({
      workflowId,
      onChanged: () => void refreshWorkflowIdentity(),
      onCreated: (created: string) => void bindSession(created),
      onEditTrigger: () => {
        // The trigger opens the right sheet — the same panel a step opens into.
        // Selecting the trigger is like selecting a step.
        setEditingTrigger(true);
        setSelectedStepId(null);
        setAddTarget(null);
      },
      // Every `+` on the canvas: open the connector→action panel in the right
      // sheet, remembering where the new step goes.
      onAddStep: (placement: Placement) => {
        setAddTarget({ placement });
        setSelectedStepId(null);
        setEditingTrigger(false);
      },
    }),
    [workflowId, refreshWorkflowIdentity, bindSession],
  );

  // Wire the buffer's post-save callback now its dependencies exist: a Save that
  // CREATED the workflow binds the session to the new id; either way the saved
  // draft is re-read so the canvas shows the persisted version and the buffer
  // clears to nothing.
  onPendingSavedRef.current = (created) => {
    if (created && created !== workflowId) void bindSession(created);
    void refreshWorkflowIdentity();
  };

  useEffect(() => {
    void refreshWorkflowIdentity();
  }, [refreshWorkflowIdentity]);

  const missingConnections = connectionRequirements.filter(
    (requirement) => requirement.blocks_provisioning,
  );
  // A version is already provisioned and running — publishing replaces it.
  const isLive = workflowBadge === "live" || workflowBadge === "live_editing";
  // The flow panel opens once the agent (or a saved draft) has actually composed steps.
  const composed = (workflow?.steps?.length ?? 0) > 0;
  // The panel is ALWAYS there. Its CONTENT switches on session state:
  // chit-chat (no workflow, nothing building) → starter prompts + templates;
  // authoring underway → live stages; workflow attached → the saved draft.
  const planPending = messages.some(
    (message) => message.plan && (message.planStatus ?? "pending") === "pending",
  );

  // What the empty panel says while nothing is saved yet: the live stage when
  // a turn is running, the review nudge when a plan is waiting, else an invite.
  const activeStage = progress?.order.findLast(
    (step) => progress.stages[step] === "active",
  );
  // Authoring is a ONE-WAY DOOR. The signals below are per-turn — RUN_STARTED
  // clears `progress`, so reading them directly made the welcome and the
  // template panel come BACK between turns (visible whenever an authoring turn
  // ended without a workflow, e.g. while the agent was asking its questions).
  const authoringSignal =
    planPending ||
    compositionStarted ||
    progress?.route === "finding_capabilities" ||
    progress?.route === "building_workflow" ||
    progress?.route === "authoring_workflow";
  const [authoringStarted, setAuthoringStarted] = useState(false);
  useEffect(() => {
    if (authoringSignal) setAuthoringStarted(true);
  }, [authoringSignal]);
  // The route can swap sessions without remounting; a latch is per-session.
  useEffect(() => {
    setAuthoringStarted(false);
  }, [sessionId]);
  /**
   * Phase one — one centred question, no panes.
   *
   * A sentence has to exist before anything can sit beside it, so a fresh
   * text-first session opens on the question alone. "Start on a blank canvas"
   * skips it: the split opens immediately with the empty canvas and its
   * placeholder cards.
   */
  const showWelcome = workflowId === null && !authoringStarted && !canvasRequested;
  const buildingLabel = planPending
    ? "Plan ready — review and approve it in the chat"
    : streaming && activeStage
      ? `${PROGRESS_LABELS[activeStage]}…`
      : compositionStarted
        ? "Starting workflow composition…"
        : null;
  const [deploying, setDeploying] = useState(false);
  // The step the server is on right now, for the button label.
  const [deployStep, setDeployStep] = useState<DeployFrame["step"]>(null);
  const [publishRequest, setPublishRequest] = useState<PublishRequest>(null);

  // A chat turn writes to the same draft the buffer targets, so hands-on edits
  // are flushed FIRST — otherwise the agent moves the draft past the version the
  // buffer is based on and the next Save conflicts. A rejected flush stops the
  // turn; the buffer stays so it can be fixed.
  const send = useCallback(
    async (...args: Parameters<typeof sendChat>) => {
      if (pending.dirty && !(await pending.save())) return;
      sendChat(...args);
    },
    [pending, sendChat],
  );

  useEffect(() => {
    if (workflow?.name?.trim()) setWorkflowNameDraft(workflow.name.trim());
  }, [workflow?.name]);

  const displayedWorkflowName = workflow?.name?.trim() || workflowNameDraft || t("newWorkflowTitle");

  const renameWorkflow = useCallback(
    (name: string) => {
      const nextName = name.trim();
      if (!nextName || nextName === workflow?.name?.trim()) return;
      setWorkflowNameDraft(nextName);
      send(`Rename workflow to ${nextName}`);
    },
    [send, workflow?.name],
  );

  // Connecting an integration happens on the Integrations screen (real guided-login /
  // credential flow). Route there instead of faking a local "connected" toggle.
  const connect = (ref: string) => {
    router.push(`/integrations?connect=${encodeURIComponent(ref)}`);
  };

  const deploy = useCallback(async () => {
    if (deploying) return;
    // Can't deploy until composition has created + bound the workflow.
    if (!workflowId) {
      toast.info("Finish composing the workflow first.");
      return;
    }
    // Publish the SAVED workflow — flush any hands-on edits first.
    if (pending.dirty && !(await pending.save())) return;
    setDeploying(true);
    setDeployStep(null);
    try {
      // The server streams each step and ends on completed/failed, so there is
      // nothing to poll — the terminal frame IS the outcome.
      let outcome: DeployFrame | null = null;
      await streamDeploy(workflowId, (frame) => {
        if (frame.type === "step") setDeployStep(frame.step);
        if (frame.type === "completed" || frame.type === "failed") outcome = frame;
      });
      if (outcome === null) {
        toast.error("Publish ended without a result. Please try again.");
      } else if ((outcome as DeployFrame).type === "completed") {
        toast.success("Published — workflow is now live.");
        setWorkflowBadge("live");
        setHasPendingDraft(false);
      } else {
        const failure = outcome as DeployFrame;
        const blockers = failure.blockers ?? [];
        toast.error(
          blockers.length > 0
            ? `Can't publish yet: ${blockers.join(", ")}`
            : failure.detail ?? "Publish failed.",
        );
      }
    } catch {
      toast.error("Publish request failed. Please try again.");
    } finally {
      setDeploying(false);
      setDeployStep(null);
    }
  }, [deploying, workflowId, pending]);

  // NOTE: v0 had an "install now, or keep editing?" HITL gate here
  // (SaveDraftNode → CUSTOM interaction, answered via a dedicated
  // respond-to-interaction call) that auto-deployed on "install". v1 has no
  // equivalent yet — conversation_service_v1's execution agent is read-only
  // (list_runs only; no publish/deploy tool wired). Deploying is the explicit
  // "Publish" button below until that lands.

  const queueRun = useCallback(async (inputJson: Record<string, unknown>) => {
    if (running || !workflowId) return;
    // Run the SAVED workflow — flush hands-on edits first so a run reflects what
    // the canvas shows, not the last persisted version.
    if (pending.dirty && !(await pending.save())) return;
    setRunning(true);
    try {
      await triggerRun(workflowId, { inputs: inputJson });
      toast.success("Run queued — check Runs for progress.");
      setRunDialogOpen(false);
    } catch {
      toast.error("Failed to queue run. Please try again.");
    } finally {
      setRunning(false);
    }
  }, [running, workflowId, pending]);

  const handleRun = useCallback(() => {
    if (running || !workflowId) return;
    const inputs = workflow?.inputs ?? [];
    if (inputs.length === 0) {
      void queueRun({});
      return;
    }
    setRunInputValues(
      Object.fromEntries(
        inputs.map((input) => [
          input.name,
          input.type === "boolean"
            ? Boolean(input.default ?? false)
            : input.default == null
              ? ""
              : String(input.default),
        ]),
      ),
    );
    setRunDialogOpen(true);
  }, [queueRun, running, workflow, workflowId]);

  const submitRun = useCallback(() => {
    const inputs = workflow?.inputs ?? [];
    const missingInput = inputs.find((input) => {
      const value = runInputValues[input.name];
      return input.required && value !== true && String(value ?? "").trim() === "";
    });
    if (missingInput) {
      toast.error(`${missingInput.label ?? missingInput.name} is required.`);
      return;
    }
    const inputJson = Object.fromEntries(
      inputs.map((input) => {
        const value = runInputValues[input.name];
        if (input.type === "number" || input.type === "integer") {
          return [input.name, value === "" ? null : Number(value)];
        }
        if (input.type === "boolean") return [input.name, Boolean(value)];
        return [input.name, value];
      }),
    );
    void queueRun(inputJson);
  }, [queueRun, runInputValues, workflow]);

  // Block on the draft fetch only for an already-bound workflow; a fresh chat
  // renders immediately with an empty flow panel that fills in as it composes.
  if (workflowId && draft === undefined) {
    return (
      <div className="flex min-h-0 flex-1 items-center justify-center">
        <Loader2 className="size-5 animate-spin text-on-surface-variant" />
      </div>
    );
  }

  // The pen rule: one hand writes at a time. While Lavanya's turn is streaming
  // she holds the pen — a canvas edit made mid-turn would sit on a base her work
  // is about to replace, which is the one real conflict window. Refusing the
  // edit with a word closes it; everything else about the buffer is unchanged.
  const gatedPending = working
    ? {
        ...pending,
        push: (op: WorkflowOperation): string | undefined => {
          void op;
          toast.info("Lavanya is editing — one moment.");
          return undefined;
        },
      }
    : pending;

  return (
    <PendingEditsProvider value={gatedPending}>
    <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
      <header className="flex shrink-0 items-center justify-between gap-4 border-b border-outline-variant px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            // A piece conversation goes back to its app.
            href={appId ? `/apps/${appId}/setup` : "/workflows/new"}
            aria-label={appId ? "Back" : "Back to New Workflow"}
            className="flex size-8 items-center justify-center rounded-full text-on-surface-variant hover:bg-surface-container"
          >
            <ArrowLeft className="size-4" />
          </Link>
          <div className="flex size-8 items-center justify-center rounded-full bg-primary text-xs font-semibold text-on-primary">
            L
          </div>
          <div className="hidden flex-col leading-tight sm:flex">
            <span className="text-sm font-medium text-on-surface">Lavanya</span>
            <span className="flex items-center gap-1 text-[11px] text-primary">
              <span className="size-1.5 rounded-full bg-primary" />
              {t("buildingWithYou")}
            </span>
          </div>
          <span className="ml-2 truncate text-sm font-semibold text-on-surface">
            {workflow
              ? t(isAgent ? "assistant" : "procedure", { name: displayedWorkflowName })
              : displayedWorkflowName}
          </span>
          {/* A piece being built FOR an app says so — and offers the way back. */}
          {appId ? (
            <Link
              href={`/apps/${appId}/setup`}
              className="hidden shrink-0 text-xs font-medium text-primary underline-offset-2 hover:underline sm:inline"
            >
              Back to {app?.name ?? "your app"}
            </Link>
          ) : null}
        </div>

        <div className="flex items-center gap-4">
          {composed ? (
            <>
              <Tabs value={tab} onValueChange={setTab}>
                <TabsList>
                  <TabsTrigger value="flow">{t("flowTab")}</TabsTrigger>
                  <TabsTrigger value="configuration">
                    {t("configurationTab")}
                  </TabsTrigger>
                  <TabsTrigger value="permissions">
                    {t("credentialsTab")}
                  </TabsTrigger>
                </TabsList>
              </Tabs>
              {isLive && (
                <Button
 variant="outline"
                  onClick={handleRun}
                  disabled={running}
                  className="gap-1.5">
                  {running ? (
                    <Loader2 className="animate-spin" />
                  ) : (
                    <Play />
                  )}
                  {running ? "Queuing…" : "Run Now"}
                </Button>
              )}
              {/* The document's ONE status: whose work is where. Lavanya's
                  edits persist as she makes them; yours buffer until Save — the
                  chip says which state you're in, and IS the Save button when
                  there is something to save. */}
              {working ? (
                <span className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-primary/8 px-3 text-xs font-medium text-primary">
                  <Loader2 className="size-3.5 animate-spin" />
                  Lavanya is editing…
                </span>
              ) : pending.dirty ? (
                <Button
                  variant="outline"
                  onClick={() => void pending.save()}
                  disabled={pending.saving}
                  className="gap-1.5 border-amber-500/50 text-amber-700 hover:border-amber-500 dark:text-amber-400"
                >
                  {pending.saving ? (
                    <Loader2 className="animate-spin" />
                  ) : (
                    <Save />
                  )}
                  {pending.saving
                    ? "Saving…"
                    : pending.ops.length > 1
                      ? `Save ${pending.ops.length} edits`
                      : "Save"}
                </Button>
              ) : composed ? (
                <span className="inline-flex h-8 items-center gap-1.5 px-1 text-xs text-on-surface-variant">
                  <span className="size-1.5 rounded-full bg-primary" />
                  Saved
                </span>
              ) : null}
              {workflowBadge !== "live" || hasPendingDraft ? (
                <Button
 // Always opens the dialog — it decides what to say, including
                  // explaining a publish that can't happen yet.
                  onClick={() => setPublishRequest({ action: "publish" })}
                  disabled={deploying}
                >
                  {deploying ? (
                    <Loader2 className="animate-spin" />
                  ) : (
                    <Rocket />
                  )}
                  {deploying ? DEPLOY_STEP_LABEL[deployStep ?? "start"] : "Publish"}
                </Button>
              ) : null}
            </>
          ) : (
            <span className="rounded-full bg-surface-container-high px-3 py-1 text-xs font-medium text-on-surface-variant">
              {compositionStarted ? "Composing workflow" : t("newWorkflowTitle")}
            </span>
          )}
        </div>
      </header>

      <AlertDialog open={runDialogOpen} onOpenChange={setRunDialogOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Run {displayedWorkflowName}</AlertDialogTitle>
            <AlertDialogDescription>
              Provide the inputs for this run. These values are used only for this execution.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <div className="grid gap-4 py-2">
            {(workflow?.inputs ?? []).map((input) => {
              const label = input.label ?? input.name.replaceAll("_", " ");
              if (input.type === "boolean") {
                return (
                  <label key={input.name} className="flex items-center gap-3 text-sm font-medium">
                    <input
                      type="checkbox"
                      checked={Boolean(runInputValues[input.name])}
                      onChange={(event) =>
                        setRunInputValues((current) => ({
                          ...current,
                          [input.name]: event.target.checked,
                        }))
                      }
                      className="size-4 accent-primary"
                    />
                    {label}
                  </label>
                );
              }
              return (
                <div key={input.name} className="grid gap-1.5">
                  <Label htmlFor={`run-input-${input.name}`}>
                    {label}{input.required ? " *" : ""}
                  </Label>
                  <Input
                    id={`run-input-${input.name}`}
                    type={input.type === "number" || input.type === "integer" ? "number" : "text"}
                    value={String(runInputValues[input.name] ?? "")}
                    onChange={(event) =>
                      setRunInputValues((current) => ({
                        ...current,
                        [input.name]: event.target.value,
                      }))
                    }
                  />
                  {input.description ? (
                    <p className="text-xs text-on-surface-variant">{input.description}</p>
                  ) : null}
                </div>
              );
            })}
          </div>
          <AlertDialogFooter>
            <AlertDialogCancel disabled={running}>Cancel</AlertDialogCancel>
            <AlertDialogAction onClick={submitRun} disabled={running}>
              {running ? <Loader2 className="size-4 animate-spin" /> : <Play className="size-4" />}
              {running ? "Queuing…" : "Run workflow"}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>

      <PublishConfirmDialog
        request={publishRequest}
        workflowName={displayedWorkflowName}
        isLive={isLive}
        readiness={readiness}
        busy={deploying || running}
        onCancel={() => setPublishRequest(null)}
        onPublish={() => void deploy()}
        onRun={handleRun}
        onRecheck={refreshReadiness}
      />

      {/* PHASE ONE — nothing exists yet, so there is nothing to put beside the
          question. The split used to open immediately with a template gallery on
          the right; templates live in the Library now, and two empty panes are a
          lot of nothing to hand someone who has just clicked "build your own".
          The panes open in phase two, when the first step gives them something to
          show. */}
      {showWelcome ? (
        <div className="flex min-h-0 flex-1 flex-col overflow-hidden">
          {/* No scroller of our own here. `AssistantChatPane` is `h-full` and owns
              its scrolling — its thread viewport scrolls and its composer is
              pinned to the bottom of that height. Wrapping it in an
              `overflow-y-auto` box gave the page two nested scrollers, so the
              composer scrolled away with the thread and any card in it
              (a plan card, a template card) was clipped by the outer box. */}
          <div className="min-h-0 flex-1">
            <AssistantChatPane
              messages={messages}
              progress={progress}
              suggestions={suggestions}
              working={working}
              streaming={streaming}
              centered
              error={chatError ?? sessionError}
              onSubmit={send}
              turn={chat}
              welcome={<ChatWelcome onPrompt={send} />}
              onExecute={(action) => setPublishRequest({ action })}
              initialMode={initialComposerMode}
            />
          </div>
        </div>
      ) : (
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <ResizablePanelGroup direction="horizontal" className="min-h-0 flex-1">
            {panelOpen ? (
              <>
                {/* Lavanya, always — there are no modes. The panel is the
                    conversation (typed or spoken); the canvas is the document;
                    the right sheet is whatever one thing you're acting on. */}
                <ResizablePanel
                  ref={panelRef}
                  defaultSize={34}
                  minSize={18}
                  maxSize={52}
                  className="min-w-0"
                >
                  <AssistantChatPane
                    messages={messages}
                    progress={progress}
                    suggestions={suggestions}
                    working={working}
                    streaming={streaming}
                    centered={false}
                    error={chatError ?? sessionError}
                    onSubmit={send}
                    turn={chat}
                    // The chat card and the toolbar button raise the same
                    // dialog.
                    onExecute={(action) => setPublishRequest({ action })}
                    initialMode={initialComposerMode}
                  />
                </ResizablePanel>
                <ResizableHandle withHandle />
              </>
            ) : null}
            <ResizablePanel minSize={30} className="min-w-0">
              <div className="relative h-full">
              {/* Collapsed: one control to bring the panel back, over the canvas
                  rather than in a strip that would cost the width we just won. */}
              {!panelOpen ? (
                <button
                  type="button"
                  onClick={() => setPanelOpen(true)}
                  title="Show the panel (⌘\)"
                  // BELOW the lifecycle bar, not over it: at top-3 this button
                  // sat on the progress row and hid the workflow's own status.
                  className="absolute left-3 top-14 z-20 flex items-center gap-1.5 rounded-lg border border-outline-variant bg-card px-2 py-1.5 text-xs text-on-surface-variant shadow-sm transition-colors hover:border-primary hover:text-primary"
                >
                  <PanelLeftOpen className="size-3.5" />
                  Chat
                </button>
              ) : null}
              {/* The stage takes the place of the CANVAS only. Configuration and
                  Credentials are the same two panels either way, so they stay
                  with `FlowPane`, which is what owns them. */}
              {isAgent && tab === "flow" ? (
                <AgentStage
                  workflow={workflow}
                  progress={progress}
                  live={isLive}
                  schedules={schedules}
                  hasPendingDraft={hasPendingDraft}
                  openCard={editingTrigger ? "when" : agentCard}
                  onOpenCard={(card) => {
                    // "When it works" IS the trigger question, so it opens the
                    // panel the canvas already uses rather than a second one
                    // that would have to be kept in step with it.
                    setEditingTrigger(card === "when")
                    setAgentCard(card === "when" ? null : card)
                    setSelectedStepId(null)
                    setAddTarget(null)
                  }}
                />
              ) : (
              <FlowPane
                tab={tab}
                // Nothing built yet still shows a canvas: an empty document
                // renders the start node and its placeholder cards, which is the
                // honest picture and the thing every add point adds to.
                workflow={workflow ?? EMPTY_CANVAS}
                composingLabel={buildingLabel}
                progress={progress}
                live={isLive}
                setupRequirementRefs={setupRequirementRefs}
                missingRequirements={missingConnections}
                connectionRequirements={connectionRequirements}
                schedules={schedules}
                hasPendingDraft={hasPendingDraft}
                workflowId={workflowId}
                onConnect={connect}
                onSchedulesChange={setSchedules}
                onEditInstruction={send}
                onSelectStep={(stepId) => {
                  // Selecting a step opens the SHEET — it belongs to the
                  // selection, not to how you are authoring. A node click also
                  // cancels whatever the sheet was asking: it is a newer and
                  // more specific instruction.
                  setSelectedStepId(stepId)
                  setEditingTrigger(false)
                  setAddTarget(null)
                }}
                selectedStepId={selectedStepId}
                // The sheet is 21rem and covers the canvas's right edge; the
                // graph frames into what is left rather than parking under it.
                // Trigger and add-a-step open the same sheet, so they inset too.
                rightInset={
                  tab === "flow" && (selectedStepId || editingTrigger || addTarget)
                    ? 336
                    : 0
                }
                highlightIds={highlightIds}
                authoring={authoring}
                onRenameWorkflow={renameWorkflow}
              />
              )}
              {/* The one right sheet: a step's fields, the trigger question, or
                  the connector→action picker — whichever single thing you're
                  acting on. Over the canvas rather than beside it. */}
              {tab === "flow" ? (
                <InspectorSheet
                  workflowId={workflowId}
                  workflow={workflow}
                  selectedStepId={selectedStepId}
                  onSelectStep={setSelectedStepId}
                  onChanged={() => void refreshWorkflowIdentity()}
                  editingTrigger={editingTrigger}
                  onTriggerHandled={() => setEditingTrigger(false)}
                  onScheduleAdded={(schedule) =>
                    setSchedules((current) => [...current, schedule])
                  }
                  onCreated={(created) => void bindSession(created)}
                  adding={addTarget}
                  // A picked action lands in the buffer inside the sheet; the
                  // minted id comes back so the SAME sheet flows into the new
                  // step's fields — pick app → pick action → fill, one motion.
                  onAdded={(stepId) => {
                    setAddTarget(null)
                    setSelectedStepId(stepId)
                  }}
                  onAddCancelled={() => setAddTarget(null)}
                  onAddStep={(placement) => {
                    setAddTarget({ placement })
                    setSelectedStepId(null)
                    setEditingTrigger(false)
                  }}
                  agentCard={agentCard === "when" ? null : agentCard}
                  onAgentCardHandled={() => setAgentCard(null)}
                />
              ) : null}
              </div>
            </ResizablePanel>
          </ResizablePanelGroup>
      </div>
      )}
    </div>
    </PendingEditsProvider>
  );
}

