"use client"

/**
 * RunMonitorView — the live run page.
 *
 * Snapshot → catch-up → stream (the locked contract):
 *   1. Load the run (carries `links` + `latest_event_sequence`) and its step
 *      scoreboard via REST.
 *   2. Replay missed events from `links.events` (catch-up; HITL questions are
 *      live-only and never replayed by the BE).
 *   3. Attach the shared stream core to `links.stream`; `run.step.*` events keep
 *      the scoreboard fresh, every event lands in the activity feed, terminal
 *      events refetch the run for its result. No polling of the event log.
 *
 * Layout adapts to the run's own step scoreboard:
 *   - Browser runs (a step whose `step_type === "browser"`) get a 3-panel cockpit
 *     — steps + live logs · browser view · action-required (HITL) — with a bottom
 *     status bar. The centre is a placeholder until a live browser embed ships;
 *     once the run is terminal it shows the result payload instead.
 *   - Everything else gets the simplified single column (details · steps ·
 *     outputs · logs). Detection is purely from existing step data; if no browser
 *     step is present the centre panel is simply never shown.
 *
 * Visuals come from the shared layer (lib/status, lib/format, StatusChip,
 * ui/meta-row, ui/async-states, features/runs/panels) — no local status maps or
 * formatters live here.
 */

import { useCallback, useEffect, useRef, useState } from "react"

import { PageError, PageLoading } from "@/components/ui/async-states"
import { LiveIndicator } from "@/components/ui/live-indicator"
import {
  ActivityPane,
  BrowserFrame,
  GateAlertBar,
  GateBand,
  OutputPane,
  QueuedView,
  RunHeaderBar,
  StepsPane,
  anchorGates,
} from "@/features/runs/cockpit"
import { isBrowserStep, toActivityItem, type ActivityItem } from "@/features/runs/panels"
import {
  getRun,
  isTerminalRun,
  listRunEvents,
  listRunSteps,
  type RunStep,
  type WorkflowRunDetail,
} from "@/lib/api/runs"
import {
  completeInteraction,
  listRunInteractions,
  type RunInteraction,
} from "@/lib/api/interactions"
import { getWorkflow } from "@/lib/api/workflows"
import type { WorkflowDomainEvent } from "@/lib/sdk/contract"
import { useRunEventStream } from "@/lib/sdk/stream"

/** Domain event type → scoreboard status (mirror of the BE producer's map). */
const EVENT_TO_STEP_STATUS: Partial<Record<string, RunStep["status"]>> = {
  "run.step.started": "running",
  "run.step.finished": "completed",
  "run.step.error": "failed",
}

const TERMINAL_EVENT_TYPES = new Set(["run.completed", "run.failed", "run.cancelled"])

/** Activity feed cap — the page shows recent history, not the whole log. */
const MAX_ACTIVITY_ITEMS = 200

export function RunMonitorView({ runId }: { runId?: string }) {
  const [run, setRun] = useState<WorkflowRunDetail | null>(null)
  const [steps, setSteps] = useState<RunStep[]>([])
  const [activity, setActivity] = useState<ActivityItem[]>([])
  const [interactions, setInteractions] = useState<RunInteraction[]>([])
  const [workflowName, setWorkflowName] = useState<string | null>(null)
  /** Which step the user is looking at — null follows the run itself. */
  const [pinnedStepId, setPinnedStepId] = useState<string | null>(null)
  /** A gate was answered and the run has not woken yet. The answer travels
   *  backend → queue → container → parked run, so there is a real gap here
   *  that would otherwise read as a frozen page. */
  const [waking, setWaking] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState(false)
  // Bumped by the error "Try again" action to re-run the initial load effect.
  const [reloadNonce, setReloadNonce] = useState(0)

  // Catch-up cursor + activity dedupe survive re-renders without re-subscribing.
  const lastSequenceRef = useRef(0)
  const seenActivityIdsRef = useRef<Set<string>>(new Set())

  const appendActivity = useCallback((events: WorkflowDomainEvent[]) => {
    if (events.length === 0) return
    setActivity((current) => {
      const seen = seenActivityIdsRef.current
      const fresh = events.filter((event) => {
        if (seen.has(event.event_id)) return false
        seen.add(event.event_id)
        return true
      })
      if (fresh.length === 0) return current
      return [...current, ...fresh.map(toActivityItem)].slice(-MAX_ACTIVITY_ITEMS)
    })
  }, [])

  /** Fold one step event into the scoreboard (the live mirror of the BE projector). */
  const applyStepEvent = useCallback((event: WorkflowDomainEvent) => {
    const status = EVENT_TO_STEP_STATUS[event.event_type]
    const stepId = event.step_id
    if (!status || !stepId) return
    setSteps((current) => {
      const index = current.findIndex((step) => step.step_id === stepId)
      const now = event.timestamp
      if (index === -1) {
        const payload = (event.payload ?? {}) as Record<string, unknown>
        return [
          ...current,
          {
            step_id: stepId,
            step_label: typeof payload.stepName === "string" ? payload.stepName : null,
            step_type: null,
            status,
            started_at: status === "running" ? now : null,
            completed_at: status === "completed" || status === "failed" ? now : null,
            duration_ms: null,
            attempt_count: 1,
            error_summary: status === "failed" ? (event.message ?? null) : null,
          },
        ]
      }
      const next = [...current]
      const step = { ...next[index], status }
      if (status === "running" && !step.started_at) step.started_at = now
      if (status === "completed" || status === "failed") {
        step.completed_at = now
        if (step.started_at) {
          step.duration_ms = Math.max(
            0,
            new Date(now).getTime() - new Date(step.started_at).getTime(),
          )
        }
        if (status === "failed") step.error_summary = event.message ?? null
      }
      next[index] = step
      return next
    })
  }, [])

  const refreshSnapshot = useCallback(async () => {
    if (!runId) return
    const detail = await getRun(runId)
    setRun(detail)
    setSteps(await listRunSteps(detail.links.steps))
    return detail
  }, [runId])

  const refreshInteractions = useCallback(async () => {
    if (!runId) return
    try {
      setInteractions(await listRunInteractions(runId))
    } catch {
      // best-effort — a fetch miss shouldn't blank the page
    }
  }, [runId])

  /** Answer a HITL gate (approve/reject). The run resumes; refresh status + gates. */
  const answer = useCallback(
    async (interaction: RunInteraction, value: Record<string, unknown>) => {
      // The card owns its own submitting spinner; here we just persist + refresh.
      // Re-throw on failure so the card resets and the gate stays actionable.
      await completeInteraction(interaction.id, value)
      setWaking(true)
      await Promise.all([refreshSnapshot(), refreshInteractions()])
    },
    [refreshSnapshot, refreshInteractions],
  )

  /** Error "Try again": reset transient state and re-run the initial load. */
  const retry = useCallback(() => {
    seenActivityIdsRef.current = new Set()
    lastSequenceRef.current = 0
    setRun(null)
    setSteps([])
    setActivity([])
    setInteractions([])
    setWaking(false)
    setError(false)
    setLoading(true)
    setReloadNonce((n) => n + 1)
  }, [])

  // 1) Snapshot + 2) initial catch-up (events persisted before we attached).
  useEffect(() => {
    if (!runId) {
      setLoading(false)
      setError(true)
      return
    }
    let cancelled = false
    void (async () => {
      try {
        const detail = await getRun(runId)
        if (cancelled) return
        setRun(detail)
        const [stepRows, eventsPage] = await Promise.all([
          listRunSteps(detail.links.steps),
          listRunEvents(detail.links.events, 0),
        ])
        if (cancelled) return
        setSteps(stepRows)
        appendActivity(eventsPage.items.map((item) => item.value))
        lastSequenceRef.current = eventsPage.latest_sequence
        setLoading(false)
        void refreshInteractions()
      } catch {
        if (!cancelled) {
          setError(true)
          setLoading(false)
        }
      }
    })()
    return () => {
      cancelled = true
    }
  }, [runId, reloadNonce, appendActivity, refreshInteractions])

  // Status + gate poll. The run domain stream carries step/activity events but NOT
  // the run-status transitions (queued→running→waiting_approval) or HITL gates, so
  // the status chip would freeze at the snapshot value. While the run is non-terminal
  // we re-read the run row (correct status) + its pending gates on a short interval.
  useEffect(() => {
    if (!runId || !run || isTerminalRun(run.status)) return
    const timer = setInterval(() => {
      void refreshSnapshot().catch(() => {})
      void refreshInteractions()
    }, 4000)
    return () => clearInterval(timer)
  }, [runId, run, refreshSnapshot, refreshInteractions])

  // 3) Live stream (page-scoped: attaches here, torn down instantly on leave).
  const streamEnabled = !!run && !isTerminalRun(run.status)
  const { connected } = useRunEventStream({
    streamPath: run?.links.stream ?? null,
    enabled: streamEnabled,
    onEvent: (event) => {
      appendActivity([event])
      applyStepEvent(event)
      if (typeof event.sequence === "number") {
        lastSequenceRef.current = Math.max(lastSequenceRef.current, event.sequence)
      }
      if (TERMINAL_EVENT_TYPES.has(event.event_type)) {
        // Terminal: pull the final run row + result (outputs land post-collect).
        void refreshSnapshot()
      }
    },
    onConnected: () => {
      // Every (re)connect: close the gap between snapshot/last-drop and now.
      if (!run) return
      void listRunEvents(run.links.events, lastSequenceRef.current)
        .then((page) => {
          appendActivity(page.items.map((item) => item.value))
          lastSequenceRef.current = Math.max(
            lastSequenceRef.current,
            page.latest_sequence,
          )
        })
        .catch(() => {})
      void refreshSnapshot().catch(() => {})
    },
  })

  // The run has woken (or the gate list emptied) — drop the waiting message.
  // The timeout is the backstop: if the resume never lands, the page must not
  // sit there claiming it is about to.
  useEffect(() => {
    if (!waking) return
    if (run && run.status !== "waiting_approval") {
      setWaking(false)
      return
    }
    const timer = setTimeout(() => setWaking(false), 20_000)
    return () => clearTimeout(timer)
  }, [waking, run])

  // Best-effort workflow name for the header (detail payload carries only the id).
  useEffect(() => {
    if (!run?.workflow_id) return
    let cancelled = false
    getWorkflow(run.workflow_id)
      .then((wf) => {
        if (!cancelled) setWorkflowName(wf.name)
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [run?.workflow_id])

  const terminalRun = run ? isTerminalRun(run.status) : false

  // A gate belongs to the step that raised it; one that carries no usable step
  // id falls back to the running step, which is the step that raised it in
  // practice. See `anchorGates`.
  const { byStep: gatesByStep, floating: floatingGates } = anchorGates(interactions, steps)
  const runningStep = steps.find((s) => s.status === "running") ?? null
  const gateSteps = new Set(gatesByStep.keys())
  if (floatingGates.length > 0 && runningStep) gateSteps.add(runningStep.step_id)

  // Which step the activity section scopes to. The run drives it until the user
  // picks a step in the panel; after that their choice sticks, and an arriving
  // gate only raises the bar rather than yanking the view.
  const gateStep = steps.find((step) => gateSteps.has(step.step_id)) ?? null
  const autoStep =
    gateStep ??
    steps.find((step) => step.status === "failed") ??
    runningStep ??
    steps[steps.length - 1] ??
    null
  const selectedStep =
    (pinnedStepId ? steps.find((step) => step.step_id === pinnedStepId) : null) ?? autoStep
  const selectedGate = selectedStep
    ? (gatesByStep.get(selectedStep.step_id) ??
      (runningStep && selectedStep.step_id === runningStep.step_id ? (floatingGates[0] ?? null) : null))
    : null
  const offscreenGateStep =
    gateStep && selectedStep && gateStep.step_id !== selectedStep.step_id ? gateStep : null

  // The browser frame exists only while a browser step is actually running —
  // with no session there is nothing to frame, so it is not rendered at all.
  const browserStep =
    (!terminalRun && steps.find((step) => isBrowserStep(step) && step.status === "running")) || null

  return (
    <div className="flex h-full min-h-0 flex-col overflow-hidden bg-background">
      {/* ─── Body ─── */}
      <div className="min-h-0 flex-1 overflow-hidden">
        {loading ? (
          <PageLoading />
        ) : error || !run ? (
          <PageError
            message="Could not load this run."
            backHref="/runs"
            backLabel="Back to runs"
            onRetry={retry}
          />
        ) : run.status === "queued" ? (
          <div className="h-full overflow-y-auto p-4 md:p-6">
            <QueuedView run={run} steps={steps} />
          </div>
        ) : (
          /* ─── Run detail on top · steps as the side panel · activity and
                 output as the remaining sections. The browser frame and the
                 gate are optional inserts above activity: neither renders when
                 there is no session and no pending gate. ─── */
          <div className="flex h-full min-h-0 flex-col gap-3 overflow-y-auto p-3 lg:gap-4 lg:overflow-hidden lg:p-4">
            <RunHeaderBar
              run={run}
              workflowName={workflowName}
              action={<LiveIndicator connected={connected} idle={!streamEnabled} />}
            />

            <div className="grid min-h-0 flex-1 gap-3 lg:grid-cols-[minmax(0,16rem)_minmax(0,1fr)] lg:gap-4">
              <StepsPane
                steps={steps}
                selectedStepId={pinnedStepId}
                gateSteps={gateSteps}
                onSelect={(stepId) =>
                  setPinnedStepId((current) => (current === stepId ? null : stepId))
                }
                className="order-2 min-h-64 lg:order-none lg:min-h-0"
              />

              <div className="order-1 flex min-h-0 flex-col gap-3 lg:order-none lg:gap-4">
                {offscreenGateStep ? (
                  <GateAlertBar
                    label={offscreenGateStep.step_label ?? "A step"}
                    onGo={() => setPinnedStepId(offscreenGateStep.step_id)}
                  />
                ) : null}

                <GateBand
                  gate={selectedGate}
                  step={selectedStep}
                  waking={waking}
                  onAnswer={answer}
                />

                {browserStep ? <BrowserFrame step={browserStep} className="min-h-48 shrink-0" /> : null}

                <ActivityPane
                  activity={activity}
                  connected={connected}
                  step={pinnedStepId ? (selectedStep ?? null) : null}
                  onClearStep={() => setPinnedStepId(null)}
                  className="min-h-64 flex-1 lg:min-h-0"
                />

                <OutputPane run={run} className="max-h-72 shrink-0" />
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
