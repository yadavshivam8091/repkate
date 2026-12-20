"use client"

import { BaseEdge, EdgeLabelRenderer, getBezierPath, type EdgeProps } from "@xyflow/react"
import { Plus } from "lucide-react"

import { Hint } from "@/components/ui/hint"
import { cn } from "@/lib/utils"

/**
 * A connection with a `+` on it.
 *
 * Adding a step is always CONTEXTUAL — Zapier, n8n and ActivePieces all put the
 * affordance on the line rather than in a toolbar, for the same reason: a global
 * "add step" button cannot say *where*, so every add lands at the end and the
 * user then has to move it. The `+` knows its own answer.
 *
 * Rendered only when the canvas is handed an `onInsert`: the same canvas draws
 * the workflow detail page, the apps wizard and a template listing, and a `+` on
 * a read-only preview would offer an edit those screens cannot perform.
 *
 * `EdgeLabelRenderer` puts the button in a DOM layer above the SVG, so it is a
 * real focusable button rather than an SVG hit-area.
 */
export type InsertEdgeData = {
  /** Insert BEFORE this step — the one the arrow points at. Gets the click's own
   *  position so the picker can open AT the plus rather than in another pane. */
  onInsert?: (targetStepId: string, at: { x: number; y: number }) => void
  /** A palette row is being dragged and would land here. The line, not just the
   *  button, has to say so — the pointer is nowhere near the plus during a drag. */
  dropActive?: boolean
  /** The pointer is on this connection — the `+` grows and takes the accent. */
  hovered?: boolean
}

export function InsertEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  markerEnd,
  style,
  target,
  data,
}: EdgeProps) {
  // A BEZIER, not an orthogonal step. The reference's wires are smooth curves
  // leaving one card's right edge and entering the next card's left edge, and the
  // curve is what makes a fan of three branch arms readable — three right-angled
  // paths at the same corner overlap into one thick line.
  const [path, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  })
  const { onInsert, dropActive, hovered } = (data ?? {}) as InsertEdgeData

  return (
    <>
      <BaseEdge
        id={id}
        path={path}
        markerEnd={markerEnd}
        style={
          dropActive
            ? { ...style, stroke: "var(--color-primary)", strokeWidth: 2.5 }
            : style
        }
      />
      {/* ALWAYS shown, one per connection. Hiding it until hover made adding a
          step in the middle of a flow undiscoverable — you had to know the line
          was a control before you could find out that it was. It only litters the
          canvas when it sits ON a card, which was a symptom of the horizontal
          layout; with the flow running downward the midpoint of every link is
          empty space. */}
      {onInsert ? (
        <EdgeLabelRenderer>
          {/* Position on the WRAPPER, not the button: the tooltip trigger wraps
              its child in a span, which would otherwise sit between the button
              and the transform that places it on the line. */}
          <div
            // `nodrag nopan` or the click pans the canvas instead.
            className="nodrag nopan pointer-events-auto absolute"
            style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
          >
            <Hint label="Add a step here">
              <button
                type="button"
                onClick={(event) => {
                  event.stopPropagation()
                  onInsert(target, { x: event.clientX, y: event.clientY })
                }}
                className={cn(
                  "flex items-center justify-center rounded-full border bg-card shadow-sm transition-all",
                  // Quiet by default, definite under the pointer: present enough
                  // to find, faint enough that six of them are not the loudest
                  // thing on the canvas.
                  dropActive || hovered
                    ? "size-6 border-primary text-primary"
                    : "size-5 border-outline-variant text-on-surface-variant/70",
                )}
                aria-label="Add a step here"
              >
                <Plus
                  className={cn(dropActive || hovered ? "size-3.5" : "size-3")}
                  strokeWidth={2.25}
                />
              </button>
            </Hint>
          </div>
        </EdgeLabelRenderer>
      ) : null}
    </>
  )
}
