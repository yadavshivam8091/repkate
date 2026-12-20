"use client"

/**
 * Custom React Flow nodes for the workflow graph: START pill, step cards
 * (mirroring the build-session mockup: icon tile, name, capability chip, status
 * chip; amber treatment for approval gates), and the dashed ghost
 * "add capability" suggestion node.
 */

import { Handle, Position, type NodeProps, type Node } from "@xyflow/react"
import { Plus } from "lucide-react"

import type { WorkflowStep } from "@/lib/sdk/contract/workflow-json"
import { cn } from "@/lib/utils"

import type { StepVisualStatus } from "./step-status"
import { StepCardHeader } from "./step-card-header"

/**
 * The card's size, matching the reference build: a compact panel you can fit six
 * of on screen, not a 360px banner. Width is fixed so a column of cards has one
 * left edge; height is whatever the content needs, floored so a card with no
 * description is not a sliver.
 */
export const NODE_WIDTH = 360
/** A floor, not a height: the card sizes to its content. 84 reserved room for a
 *  description line whether or not one existed, so a step with only a name was a
 *  title floating in an empty box. */
export const NODE_MIN_HEIGHT = 112

/**
 * A connection point, on the card's edge.
 *
 * Visible, unlike the invisible 0px handles this replaces: a dot you can see is a
 * dot you can drag, and dragging one is how two steps get wired. Straddling the
 * border rather than sitting inside the card, so it reads as belonging to the
 * connection rather than to the content.
 *
 * No label. The reference labels its ports because its flow runs left to right
 * and its branch node has three outputs that need naming; ours runs top to
 * bottom with one in and one out, where position already says which is which and
 * a word would only add ink. Labels are kept for the one case that earns them —
 * a condition's arms.
 */
export function PortDot({
  kind,
  position,
  id,
  className,
}: {
  kind: "source" | "target"
  position: Position
  id?: string
  className?: string
}) {
  return (
    <Handle
      id={id}
      type={kind}
      position={position}
      className={cn(
        "!size-2.5 !border-[1.5px] !border-outline !bg-card transition-colors",
        "hover:!border-primary",
        className,
      )}
    />
  )
}

// ─── START ──────────────────────────────────────────────────────────────────

export type StartNodeType = Node<Record<string, never>, "start">



// ─── Step card ──────────────────────────────────────────────────────────────

export type StepNodeData = {
  step: WorkflowStep
  /** The inspector sheet is showing THIS step. Driven by our own selection state
   *  rather than React Flow's, because the node list is rebuilt whenever the
   *  document changes and its own `selected` flag would be lost each time. */
  selected?: boolean
  status: StepVisualStatus
  /** What the capability DOES, from the catalogue — the sentence that tells the
   *  reader what this node is without opening it. Distinct from `detail`, which
   *  is the amber line about what is still wrong. */
  description?: string | null
  detail?: string | null
  /** This node was just changed by a PERSISTED write (a chat turn, a Save) —
   *  it glows briefly so "Lavanya edited it" is visible on the document. */
  highlight?: boolean
}

export type StepNodeType = Node<StepNodeData, "step">

export function StepNode({ data }: NodeProps<StepNodeType>) {
  const { step, selected, status, description, detail, highlight } = data
  const capability = step.tool ? (step.tool.display_name ?? step.tool.name) : null
  const gate = status === "gate"
  // The one line the body shows: what the capability DOES, falling back to its
  // catalogue name.
  const subtitle = description ?? capability

  return (
    <div
      style={{ width: NODE_WIDTH, minHeight: NODE_MIN_HEIGHT }}
      className={cn(
        "group/card flex flex-col overflow-hidden rounded-xl border bg-card shadow-sm transition-all",
        "cursor-pointer hover:shadow-md",
        gate ? "border-amber-400/50" : "border-outline-variant hover:border-primary/50",
        // Which card the panel is showing. A ring, not a border swap: a border
        // colour alone is invisible on the amber gate cards.
        selected && "!border-primary ring-2 ring-primary/20",
        // A persisted change just landed here — glow for a few seconds.
        highlight && !selected && "border-primary/60 ring-2 ring-primary/30",
      )}
    >
      <StepCardHeader step={step} status={status} subtitle={subtitle} detail={detail} />
      <PortDot kind="target" position={Position.Top} />
      <PortDot kind="source" position={Position.Bottom} />
    </div>
  )
}

// ─── Ghost "add capability" suggestion ──────────────────────────────────────

export type GhostNodeData = { label: string; onAdd?: () => void }

export type GhostNodeType = Node<GhostNodeData, "ghost">

export function GhostNode({ data }: NodeProps<GhostNodeType>) {
  return (
    <button
      type="button"
      onClick={data.onAdd}
      style={{ width: NODE_WIDTH }}
      className="flex items-center justify-center gap-2 rounded-2xl border border-dashed border-outline-variant bg-surface-container-lowest/60 px-4 py-3 text-sm font-medium text-on-surface-variant transition-colors hover:border-primary/40 hover:text-primary"
    >
      <Plus className="size-4" />
      Add capability — {data.label}
      <Handle
        type="target"
        position={Position.Left}
        className="!size-0 !min-h-0 !min-w-0 !border-0 !bg-transparent"
      />
    </button>
  )
}
