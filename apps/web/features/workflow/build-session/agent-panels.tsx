"use client"

import { useState } from "react"
import { Plus, Trash2 } from "lucide-react"

import { Textarea } from "@/components/ui/textarea"
import { ConnectorIcon } from "@/components/ui/connector-icon"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import type { AgentTool, WorkflowJson } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"

import { AddStepPanel, SECTIONS } from "./add-step-panel"
import { AGENT_CARD_TITLE, asksFirst, toolLabel, type AgentCard } from "./agent-stage"
import { usePendingEditsCtx } from "./use-pending-edits"

/**
 * One row of the agent stage, opened in the SAME right sheet a step opens into.
 *
 * There is no second inspector and no second picker here: what it can use is
 * chosen with `AddStepPanel` — the connector→action panel the canvas uses — and
 * "when it works" is not in this file at all, because it is the trigger question
 * the canvas already asks and the screen routes it straight to `TriggerPanel`.
 *
 * Every edit is buffered like every other hands-on edit, so a row updates on the
 * stage the moment you make it and persists with the next Save.
 */

/** A helper is granted apps and other helpers. A condition, a pause or a
 *  transform is a piece of a flow, and a helper has no flow to put one in — so
 *  those sections are not offered rather than being offered and refused. */
const TOOL_SECTIONS = SECTIONS.filter(
  (section) => section.key === "connector" || section.key === "agent" || section.key === "browser",
)

export function AgentCardPanel({
  card,
  workflow,
  onClose,
}: {
  /** "when" never reaches here — the screen sends it to the trigger panel. */
  card: Exclude<AgentCard, "when">
  workflow: WorkflowJson | null
  onClose: () => void
}) {
  const agent = workflow?.agent ?? null

  return (
    <div className="flex h-full min-h-0 flex-col">
      {card === "tools" ? (
        <ToolsPanel tools={agent?.tools ?? []} onClose={onClose} />
      ) : (
        <div className="flex h-full min-h-0 flex-col overflow-y-auto p-3">
          <PanelTitle card={card} onClose={onClose} />
          {card === "job" ? (
            <JobPanel instructions={agent?.instructions ?? ""} />
          ) : card === "knows" ? (
            <KnowsPanel knowledge={agent?.knowledge ?? []} />
          ) : (
            <AsksPanel workflow={workflow} />
          )}
        </div>
      )}
    </div>
  )
}

function PanelTitle({ card, onClose }: { card: AgentCard; onClose: () => void }) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="ui-label">{AGENT_CARD_TITLE[card]}</span>
      <button
        type="button"
        onClick={onClose}
        className="text-xs text-on-surface-variant underline-offset-2 hover:underline"
      >
        Close
      </button>
    </div>
  )
}

/** ITS JOB — the one thing it cannot run without. */
function JobPanel({ instructions }: { instructions: string }) {
  const pending = usePendingEditsCtx()
  /** Only what has been TYPED — the document is the value of record, exactly as
   *  a step's fields work, so an untouched box can never go stale. */
  const [draft, setDraft] = useState<string | null>(null)
  const shown = draft ?? instructions

  const commit = () => {
    const value = shown.trim()
    setDraft(null)
    if (value === instructions.trim()) return
    pending.push({ op: "set_instructions", instructions: value } as WorkflowOperation)
  }

  return (
    <>
      <p className="mt-1.5 text-xs text-on-surface-variant">
        In your own words, what should it do? Say it the way you would tell a new
        person on their first day.
      </p>
      <Textarea
        autoFocus
        value={shown}
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        rows={10}
        placeholder="Read supplier emails and flag the risky ones."
        className="mt-3 text-xs leading-relaxed"
      />
      <p className="mt-2 text-[11px] text-on-surface-variant">
        Nothing runs until you turn it on.
      </p>
    </>
  )
}

/** WHAT IT CAN USE — grant and revoke, with the canvas's own picker. */
function ToolsPanel({ tools, onClose }: { tools: AgentTool[]; onClose: () => void }) {
  const pending = usePendingEditsCtx()
  const [picking, setPicking] = useState(false)

  if (picking) {
    return (
      <AddStepPanel
        kind="action"
        title="What it can use"
        sections={TOOL_SECTIONS}
        onPick={({ capabilityRef, label }) => {
          // The label is carried onto the grant so every surface that lists it
          // later can write a name without asking the catalogue again.
          pending.push({
            op: "grant_tool",
            capability_ref: capabilityRef,
            name: label,
          } as WorkflowOperation)
          setPicking(false)
        }}
        onCancel={() => setPicking(false)}
      />
    )
  }

  return (
    <div className="flex h-full min-h-0 flex-col overflow-y-auto p-3">
      <PanelTitle card="tools" onClose={onClose} />
      <p className="mt-1.5 text-xs text-on-surface-variant">
        Only what you add here. It cannot reach anything else.
      </p>

      <div className="mt-3 flex flex-col gap-1">
        {tools.length === 0 ? (
          <p className="py-2 text-xs text-on-surface-variant">Nothing yet.</p>
        ) : (
          tools.map((tool) => (
            <div
              key={tool.capability_ref}
              className="group flex items-center gap-2 rounded-lg border border-outline-variant bg-card px-2.5 py-2"
            >
              <ConnectorIcon connector={providerOf(tool.capability_ref)} size={14} />
              <span className="min-w-0 flex-1 truncate text-xs text-on-surface">
                {toolLabel(tool)}
              </span>
              <button
                type="button"
                onClick={() =>
                  pending.push({
                    op: "revoke_tool",
                    capability_ref: tool.capability_ref,
                  } as WorkflowOperation)
                }
                title={`Stop using ${toolLabel(tool)}`}
                className="shrink-0 text-on-surface-variant opacity-0 transition-opacity hover:text-destructive group-hover:opacity-100"
              >
                <Trash2 className="size-3.5" />
              </button>
            </div>
          ))
        )}
      </div>

      <button
        type="button"
        onClick={() => setPicking(true)}
        className="mt-2 flex items-center gap-1.5 rounded-lg border border-dashed border-outline-variant px-2.5 py-2 text-xs text-on-surface-variant transition-colors hover:border-primary hover:text-primary"
      >
        <Plus className="size-3.5" />
        Add something it can use
      </button>
    </div>
  )
}

/**
 * WHAT IT KNOWS — read-only.
 *
 * Deliberately not editable: the locked operation set has nothing that adds or
 * drops a file, so a button here could only promise something no request can
 * carry. It lists what is there and says where more comes from.
 */
function KnowsPanel({ knowledge }: { knowledge: Array<{ id: string; name: string }> }) {
  return (
    <>
      <p className="mt-1.5 text-xs text-on-surface-variant">
        What it has read, and can look things up in.
      </p>
      <div className="mt-3 flex flex-col gap-1">
        {knowledge.length === 0 ? (
          <p className="py-2 text-xs text-on-surface-variant">Nothing yet.</p>
        ) : (
          knowledge.map((item) => (
            <div
              key={item.id}
              className="rounded-lg border border-outline-variant bg-card px-2.5 py-2 text-xs text-on-surface"
            >
              {item.name}
            </div>
          ))
        )}
      </div>
      <p className="mt-3 text-[11px] leading-relaxed text-on-surface-variant">
        Send a file in the chat to add to this.
      </p>
    </>
  )
}

/** WHAT IT MUST ASK FIRST — one line per thing it can use. */
function AsksPanel({ workflow }: { workflow: WorkflowJson | null }) {
  const pending = usePendingEditsCtx()
  const agent = workflow?.agent ?? null
  const tools = agent?.tools ?? []

  if (tools.length === 0) {
    return (
      <p className="mt-3 text-xs text-on-surface-variant">
        Add something it can use first, then choose what it should check with you
        before doing.
      </p>
    )
  }

  return (
    <>
      <p className="mt-1.5 text-xs text-on-surface-variant">
        It stops and checks with you before doing these.
      </p>
      <div className="mt-3 flex flex-col gap-1">
        {tools.map((tool) => {
          const { asks, fixed } = asksFirst(agent, tool)
          return (
            <div
              key={tool.capability_ref}
              className={cn(
                "flex items-center gap-2 rounded-lg border border-outline-variant bg-card px-2.5 py-2",
                // A fixed one is a fact about the thing itself, so it is stated
                // rather than offered: a switch that silently refuses to move is
                // worse than no switch.
                fixed && "opacity-80",
              )}
            >
              <ConnectorIcon connector={providerOf(tool.capability_ref)} size={14} />
              <span className="min-w-0 flex-1 truncate text-xs text-on-surface">
                {toolLabel(tool)}
              </span>
              {fixed ? (
                <span className="shrink-0 text-[10px] font-medium uppercase tracking-wide text-on-surface-variant">
                  Always asks
                </span>
              ) : (
                <input
                  type="checkbox"
                  checked={asks}
                  aria-label={`Ask before ${toolLabel(tool)}`}
                  onChange={(event) =>
                    pending.push({
                      op: event.target.checked ? "require_approval_for" : "clear_approval_for",
                      capability_ref: tool.capability_ref,
                    } as WorkflowOperation)
                  }
                  className="size-3.5 shrink-0 accent-primary"
                />
              )}
            </div>
          )
        })}
      </div>
    </>
  )
}

/** The brand icon a granted tool wears — the provider segment of its ref, the
 *  same reading the canvas gives a step. */
function providerOf(ref: string): string {
  const parts = ref.split(".")
  return parts.length >= 2 ? parts[1] : ref
}
