"use client"

import type { Schedule } from "@/lib/api/schedules"
import type { AgentSpec, WorkflowJson } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"

import { LifecycleBar } from "./LifecycleBar"
import { currentSchedule, summarizeSchedule } from "./graph/schedule-summary"

/**
 * The centre, for a helper that has no steps to draw.
 *
 * Five things are true about it — what it does, what it can reach, what it has
 * read, when it wakes up, and what it must check with you first — and that is
 * the whole document. A graph would draw one node and a lie, so the centre is
 * the five sentences instead, each one a row you open.
 *
 * ONLY the centre changes. The chat pane on the left and the right sheet are
 * exactly the ones the canvas uses, and each row opens into that same sheet a
 * step opens into — there is no second inspector and no second picker.
 */
export type AgentCard = "job" | "tools" | "knows" | "when" | "asks"

/** Every row's heading, in the order they are true in. Kept as data so the
 *  stage and the sheet's own header cannot drift apart. */
export const AGENT_CARD_TITLE: Record<AgentCard, string> = {
  job: "Its job",
  tools: "What it can use",
  knows: "What it knows",
  when: "When it works",
  asks: "What it must ask first",
}

/** The name a granted tool shows under. Set from the picker's own label when it
 *  was granted, so nothing here has to fetch the catalogue again just to write
 *  one line; the ref's last word is the fallback for a grant that arrived
 *  without one (a chat turn, an older document). */
export function toolLabel(tool: { capability_ref: string; name?: string | null }): string {
  if (tool.name) return tool.name
  const action = tool.capability_ref.split(".").pop() ?? ""
  const words = action.replace(/[-_]+/g, " ").trim()
  return words ? words.replace(/^\w/, (c) => c.toUpperCase()) : tool.capability_ref
}

/** Whether this tool asks first, and whether that is the author's doing. A
 *  requirement the capability itself carries cannot be cleared, so it is shown
 *  as a fact rather than as a switch. */
export function asksFirst(
  agent: AgentSpec | null | undefined,
  tool: { capability_ref: string; always_asks?: boolean },
): { asks: boolean; fixed: boolean } {
  const fixed = Boolean(tool.always_asks)
  return {
    fixed,
    asks: fixed || (agent?.approvals ?? []).includes(tool.capability_ref),
  }
}

/** One event's name, for the "when it works" line — the same reading the canvas
 *  gives a trigger card. */
function eventLabel(ref: string): string {
  const action = ref.split(".").pop() ?? ""
  const words = action.replace(/[-_]+/g, " ").trim()
  return words ? words.replace(/^\w/, (c) => c.toUpperCase()) : "An event"
}

export function AgentStage({
  workflow,
  progress,
  live,
  schedules,
  hasPendingDraft,
  openCard,
  onOpenCard,
}: {
  /** Never null in practice — the stage is only drawn once the document says
   *  what kind it is — but typed with the screen's own state. */
  workflow: WorkflowJson | null
  progress: import("@/features/conversation/stream/state").TurnProgressState | null
  live: boolean
  schedules: Schedule[]
  hasPendingDraft: boolean
  /** Which row the right sheet is currently open on. */
  openCard: AgentCard | null
  onOpenCard: (card: AgentCard) => void
}) {
  const agent = workflow?.agent ?? null
  const tools = agent?.tools ?? []
  const knowledge = agent?.knowledge ?? []
  const schedule = summarizeSchedule(currentSchedule(workflow, schedules, hasPendingDraft))
  const trigger = workflow?.triggers?.[0]?.capabilityRef ?? null
  const asking = tools.filter((tool) => asksFirst(agent, tool).asks)

  const rows: Array<{ card: AgentCard; value: string | null }> = [
    {
      card: "job",
      // The first line only. The whole of it lives in the sheet; the stage is a
      // list of five answers, not five paragraphs.
      value: agent?.instructions?.trim().split("\n")[0] ?? null,
    },
    {
      card: "tools",
      value: tools.length > 0 ? tools.map(toolLabel).join(" · ") : null,
    },
    {
      card: "knows",
      value: knowledge.length > 0 ? knowledge.map((item) => item.name).join(" · ") : null,
    },
    {
      card: "when",
      value: schedule ?? (trigger ? eventLabel(trigger) : null),
    },
    {
      card: "asks",
      value: asking.length > 0 ? asking.map(toolLabel).join(" · ") : null,
    },
  ]

  return (
    <div className="flex h-full min-h-0 flex-col bg-surface">
      <LifecycleBar progress={progress} live={live} hasWorkflow={Boolean(workflow)} />
      <div className="min-h-0 flex-1 overflow-y-auto px-6 py-8">
        <div className="mx-auto w-full max-w-2xl">
          {workflow?.name ? (
            <h2 className="mb-4 text-base font-semibold text-on-surface">{workflow.name}</h2>
          ) : null}
          {/* One card with five rows, not five cards: they are five answers
              about the same thing, and five separate boxes read as five
              separate things to set up. */}
          <div className="overflow-hidden rounded-2xl border border-outline-variant bg-card">
            {rows.map((row) => (
              <Row
                key={row.card}
                title={AGENT_CARD_TITLE[row.card]}
                value={row.value}
                // Only the job is a hole when it is empty — nothing runs without
                // it. The others are perfectly reasonable answers as blanks.
                needed={row.card === "job"}
                open={openCard === row.card}
                onOpen={() => onOpenCard(row.card)}
              />
            ))}
          </div>
          <p className="mt-4 text-xs text-on-surface-variant">
            Nothing runs until you turn it on.
          </p>
        </div>
      </div>
    </div>
  )
}

function Row({
  title,
  value,
  needed,
  open,
  onOpen,
}: {
  title: string
  value: string | null
  needed: boolean
  open: boolean
  onOpen: () => void
}) {
  return (
    <button
      type="button"
      onClick={onOpen}
      className={cn(
        "flex w-full items-baseline gap-4 border-b border-outline-variant px-4 py-3.5 text-left transition-colors last:border-b-0",
        open ? "bg-surface-container-high" : "hover:bg-surface-container",
      )}
    >
      {/* The heading is the label column, fixed width, so the five answers line
          up as a column you can read down. */}
      <span className="w-40 shrink-0 text-[10px] font-semibold uppercase tracking-wide text-on-surface-variant">
        {title}
      </span>
      <span
        className={cn(
          "min-w-0 flex-1 text-sm",
          value ? "text-on-surface" : needed ? "text-amber-600" : "text-on-surface-variant",
        )}
      >
        {value ?? (needed ? "Say what it should do" : "Nothing yet")}
      </span>
    </button>
  )
}
