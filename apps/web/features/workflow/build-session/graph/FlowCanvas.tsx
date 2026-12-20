"use client";

/**
 * The workflow canvas, on React Flow.
 *
 * Replaces the Three.js canvas: once nodes are directly editable we need
 * handles, drag-to-reconnect, selection and edge hit-testing, all of which
 * React Flow provides and none of which are worth hand-rolling against a
 * WebGL scene. ActivePieces — the closest product to this one — uses React
 * Flow the same way, with positions computed rather than dragged.
 *
 * Layout comes from `layoutSteps` (renderer-agnostic, DAG-safe). Edges use
 * `smoothstep`, which is orthogonal with rounded corners — the shape
 * ActivePieces hand-builds out of SVG arc fragments.
 */

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  type Edge,
  type Node,
  type EdgeTypes,
  type NodeTypes,
  ConnectionLineType,
  Handle,
  Position,
  useReactFlow,
} from "@xyflow/react";
import { CalendarClock, GitBranch, PlugZap, Plus, Sparkles } from "lucide-react";

import "@xyflow/react/dist/style.css";

import type { ConnectionRequirementOut } from "@/lib/api/workflows";
import { Button } from "@/components/ui/button";
import { layoutSteps } from "@/lib/sdk/graph/layout";
import type {
  WorkflowJson,
  WorkflowStep,
} from "@/lib/sdk/contract/workflow-json";

import { ConnectorIcon } from "@/components/ui/connector-icon";
import { cn } from "@/lib/utils";
import { missingRequiredFields, stepRef } from "../field-values";
import { useCapabilityMap } from "../use-capabilities";
import {
  CAPABILITY_DRAG_TYPE,
  readDraggedCapability,
  type Placement,
} from "../authoring";
import { usePendingEditsOptional } from "../use-pending-edits";
import type { CapabilityDetail } from "@/lib/api/integrations";
import { stepVisualStatus } from "./step-status";
import { GhostNode, PortDot, StepNode, NODE_MIN_HEIGHT, NODE_WIDTH } from "./nodes";
import { ConnectPopover } from "./connect-popover";
import { InsertEdge } from "./InsertEdge";

/**
 * Pitches — the layout returns grid cells, not pixels.
 *
 * The flow runs TOP TO BOTTOM: `depth` (how far along the chain) advances y, and
 * `column` (which branch arm) spreads x. A left-to-right version matched the
 * reference build but was wrong here — a step reads down the page the way the
 * steps list does, and the horizontal version put every `+` chip on top of a card
 * (React Flow draws edge labels in a layer ABOVE the nodes, so short horizontal
 * edges buried the trigger under its own connectors).
 */
const ROW_PITCH = NODE_MIN_HEIGHT + 64;
/** The default zoom. fitView alone shrinks a tall flow until the cards are tiny;
 *  this is a fixed, readable level (a card renders near its true size) — the
 *  user scrolls a long flow rather than reading it at a distance. "Fit view"
 *  in the controls still zooms out to show everything on demand. */
const DEFAULT_ZOOM = 0.9;
const COL_PITCH = NODE_WIDTH + 72;

export interface FlowCanvasProps {
  workflow: WorkflowJson;
  setupRequirementRefs: Set<string>;
  missingRequirements: ConnectionRequirementOut[];
  onConnect?: (ref: string) => void;
  onRenameWorkflow?: (name: string) => void;
  /** Canvas actions are phrased as chat instructions, as before. */
  onEditInstruction?: (instruction: string) => void;
  /**
   * Hands-on editing, on the canvas itself. Passing this is what puts a `+` on
   * every connection and at the end of the flow, and what makes the canvas accept
   * a dragged palette row; without it the graph is read-only, which is what the
   * workflow detail page, the apps wizard and template listings want.
   *
   * The `+` used to hand the question to the left pane, which is the wrong place
   * for it: you pointed at a gap on the canvas and the answer appeared somewhere
   * else — and until you dealt with that panel, clicking a node did nothing.
   */
  authoring?: {
    workflowId: string | null;
    /** Re-read the document — the canvas renders the version, not the attempt. */
    onChanged: () => void;
    /** The add that CREATED the workflow; the session has to be bound to it. */
    onCreated?: (workflowId: string) => void;
    /** Open the trigger picker: what starts a run is the other half of the
     *  catalogue, so it is a different question from adding a step. */
    onEditTrigger?: () => void;
    /** A `+` was clicked: open the connector→action panel in the right sheet,
     *  with where the new step goes. `null` placement = end of the flow. */
    onAddStep?: (placement: Placement) => void;
  };

  onSelectStep?: (stepId: string) => void;
  /** Which step the inspector is open on, so its card can say so. */
  selectedStepId?: string | null;
  /** Pixels of the canvas's right edge that something is covering — the
   *  inspector sheet. The graph is framed into what is LEFT, so opening the sheet
   *  never parks the flow underneath it. */
  rightInset?: number;
  /** Step ids a persisted write just touched — their nodes glow briefly. */
  highlightIds?: ReadonlySet<string>;
  suggestion?: { label: string; onAdd?: () => void } | null;
  panelLabel?: string | null;
  scheduleSummary?: string | null;
}

/** One edge type for every connection: it draws the same smoothstep line and adds
 *  a `+` only when the canvas was handed an insert handler. */
const EDGE_TYPES: EdgeTypes = { insert: InsertEdge }

const NODE_TYPES: NodeTypes = {
  trigger: TriggerNode,
  step: StepNode,
  ghost: GhostNode,
  condition: ConditionNode,
  adder: AdderNode,
};

/**
 * "Add step", under the last one.
 *
 * A LABELLED button here, unlike the bare `+` on the connections above it, and
 * the difference is deliberate: the ones between nodes sit on a line whose
 * meaning is already obvious from where it is, while this one ends the flow and
 * is the main way a workflow grows — on an empty canvas it is the only thing to
 * press, so it has to say what it does rather than make you guess a symbol.
 *
 * A tail NODE rather than a tail edge: there is nothing after the last step for
 * an edge to run to, which is exactly why this was missing before — every other
 * add rides a connection, and the end of the flow has none.
 */
function AdderNode({ data }: { data: { onAdd: (at: { x: number; y: number }) => void } }) {
  return (
    <div style={{ width: NODE_WIDTH }} className="flex justify-center">
      <button
        type="button"
        onClick={(event) => {
          event.stopPropagation();
          data.onAdd({ x: event.clientX, y: event.clientY });
        }}
        className="nodrag nopan flex items-center gap-1.5 rounded-lg border border-dashed border-outline-variant bg-card px-3 py-2 text-xs font-medium text-on-surface-variant shadow-sm transition-colors hover:border-primary hover:text-primary"
      >
        <Plus className="size-3.5" strokeWidth={2.25} />
        Add step
        <Handle
          type="target"
          position={Position.Top}
          className="!size-0 !min-h-0 !min-w-0 !border-0 !bg-transparent"
        />
      </button>
    </div>
  );
}

/** What starts the workflow: the actual trigger — an app event with its brand
 *  icon, a schedule with its summary — not "no schedule configured" for a
 *  workflow that was never meant to have one. */
type TriggerNodeData = {
  summary: string | null;
  /** First trigger's capability ref, e.g. `connector.gmail.gmail_new_email_received`. */
  triggerRef: string | null;
  /** Set when the canvas is editable: the card becomes the way to choose what
   *  starts the workflow. Nothing asked before, so a workflow with no trigger
   *  read as finished and simply never ran. */
  onEdit?: () => void;
};

export function triggerLabel(ref: string): string {
  const action = ref.split(".").pop() ?? "";
  const words = action.replace(/[-_]+/g, " ").trim();
  return words ? words.replace(/^\w/, (c) => c.toUpperCase()) : "Event";
}

function TriggerNode({ data }: { data: TriggerNodeData }) {
  const scheduled = Boolean(data.summary);
  const ref = data.triggerRef ?? "";
  const provider = ref.startsWith("connector.") ? ref.split(".")[1] : null;
  const event = Boolean(provider) && !scheduled;
  const unset = !scheduled && !event;
  return (
    <div
      style={{ width: NODE_WIDTH, minHeight: NODE_MIN_HEIGHT }}
      className={cn(
        "flex flex-col justify-center rounded-xl border bg-card px-3 py-2.5 shadow-sm transition-colors",
        // An unset trigger is a hole in the workflow, and looks like one — the
        // same amber a step with empty required fields wears.
        unset && data.onEdit ? "border-amber-400/50 bg-amber-500/[0.04]" : "border-outline-variant",
        // Looks clickable because it is: the card opens the trigger question.
        data.onEdit && "cursor-pointer hover:border-primary/60",
      )}
    >
      <div className="flex items-start gap-2.5">
        <div
          className={cn(
            "flex size-7 shrink-0 items-center justify-center rounded-lg",
            event ? "bg-surface-container" : "bg-primary/10 text-primary",
          )}
        >
          {event ? (
            <ConnectorIcon connector={provider!} size={16} />
          ) : scheduled ? (
            <CalendarClock className="size-4" strokeWidth={1.75} />
          ) : (
            <Sparkles className="size-4" strokeWidth={1.75} />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-medium uppercase tracking-wide text-on-surface-variant">
            Trigger
          </p>
          <p className="truncate text-sm font-semibold text-on-surface">
            {scheduled ? data.summary : event ? triggerLabel(ref) : "Not set"}
          </p>
        </div>
        {data.onEdit && !unset ? (
          <button
            type="button"
            onClick={(clickEvent) => {
              clickEvent.stopPropagation();
              data.onEdit?.();
            }}
            className="nodrag nopan shrink-0 self-start text-[11px] text-on-surface-variant underline-offset-2 hover:text-primary hover:underline"
          >
            Change
          </button>
        ) : null}
      </div>

      {unset && data.onEdit ? (
        <button
          type="button"
          onClick={(clickEvent) => {
            clickEvent.stopPropagation();
            data.onEdit?.();
          }}
          className="nodrag nopan mt-1 text-left text-xs font-medium text-amber-600 underline-offset-2 hover:underline dark:text-amber-400"
        >
          Choose what starts this →
        </button>
      ) : null}

      {/* A trigger takes nothing: it is where the run starts, so it has one port. */}
      <PortDot kind="source" position={Position.Bottom} />
    </div>
  );
}

/**
 * A condition forks from TWO points on its bottom edge — one handle per arm —
 * so `then` and `else` leave as separate lines instead of overlapping out of a
 * shared centre handle and only splitting further down.
 */
function ConditionNode({
  data,
}: {
  data: { step: WorkflowStep; summary: string };
}) {
  const { step, summary } = data;
  const arms: Array<{ id: "then" | "else"; label: string }> = [
    { id: "then", label: "If true" },
    { id: "else", label: "Otherwise" },
  ];
  return (
    <div
      style={{ width: NODE_WIDTH, minHeight: NODE_MIN_HEIGHT }}
      className="flex flex-col justify-center rounded-xl border border-outline-variant bg-card px-3 py-2.5 shadow-sm"
    >
      <div className="flex items-start gap-2.5">
        <div className="flex size-7 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary">
          <GitBranch className="size-4" strokeWidth={1.75} />
        </div>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold text-on-surface">
            {step.name ?? step.id}
          </p>
          <p className="truncate text-xs text-on-surface-variant">{summary}</p>
        </div>
      </div>

      {/* Labels HERE, unlike an ordinary step: "if true" and "otherwise" are the
          one case where a port's name carries information you cannot get from its
          position. Each label sits over its own dot on the bottom edge, so the
          line leaving it is identifiable at a glance. */}
      <div className="mt-2.5 flex items-end justify-between gap-2 border-t border-outline-variant/70 pt-1.5">
        {arms.map((arm) => (
          <span
            key={arm.id}
            className="text-[11px] text-on-surface-variant"
          >
            {arm.label}
          </span>
        ))}
      </div>

      <PortDot kind="target" position={Position.Top} />
      {arms.map((arm, index) => (
        <PortDot
          key={arm.id}
          id={arm.id}
          kind="source"
          position={Position.Bottom}
          className={index === 0 ? "!left-[22%]" : "!left-[78%]"}
        />
      ))}
    </div>
  );
}

function FlowCanvasInner({
  workflow,
  setupRequirementRefs,
  missingRequirements,
  onConnect,
  authoring,
  onSelectStep,
  selectedStepId,
  rightInset = 0,
  highlightIds,
  suggestion,
  scheduleSummary,
}: FlowCanvasProps) {
  const [, setSelectedId] = useState<string | null>(null);
  // Null on the read-only surfaces that share this canvas (template preview,
  // workflow detail) — those never edit, so there is no buffer to reach.
  const pending = usePendingEditsOptional();
  const layout = useMemo(() => layoutSteps(workflow.steps), [workflow.steps]);
  const editable = Boolean(authoring);

  /** What each step's capability actually is: the sentence for the card, and the
   *  required fields that decide whether it can honestly be called ready. */
  const capabilities = useCapabilityMap(workflow.steps.map((step) => stepRef(step)));

  /** A dragged row is over the canvas and this is where it would land: a step id
   *  to go before, or `null` for the end. `undefined` = no drag in progress. */
  const [dropTarget, setDropTarget] = useState<string | null | undefined>(undefined);
  /** Which link the pointer is on — the only one that shows its `+`. */
  const [hoveredEdge, setHoveredEdge] = useState<string | null>(null);
  const surface = useRef<HTMLDivElement>(null);
  /** A connection was drawn and needs its question answered: which field on the
   *  target does this output land in? */
  const [connecting, setConnecting] = useState<{
    source: WorkflowStep;
    target: WorkflowStep;
    x: number;
    y: number;
  } | null>(null);

  /** Every `+` opens the connector→action panel in the RIGHT sheet, carrying
   *  where the new step goes. Not a popover at the click point any more: the
   *  sheet is where a step's whole life happens (pick app → pick action → fill
   *  fields), so the add starts there too. */
  const openPicker = useCallback(
    (placement: Placement, _at?: { x: number; y: number }) => {
      void _at;
      authoring?.onAddStep?.(placement);
    },
    [authoring],
  );

  const insertBefore = useCallback(
    (targetStepId: string, at: { x: number; y: number }) =>
      openPicker({ placement: "before", anchor_step_id: targetStepId }, at),
    [openPicker],
  );

  const computedNodes = useMemo<Node[]>(() => {
    const placed = workflow.steps.map((step) => {
      const { depth, column } = layout.placements.get(step.id)!;
      const condition = isCondition(step);
      return {
        id: step.id,
        type: condition ? "condition" : "step",
        // Above the wires, always. Without this a card can paint under an edge
        // that crosses it, which is what buried the trigger under its own
        // connectors.
        zIndex: 1,
        position: { x: column * COL_PITCH, y: (depth + 1) * ROW_PITCH },
        data: condition
          ? { step, summary: describeCondition(step) }
          : {
              ...stepData(step, capabilities.get(stepRef(step)), setupRequirementRefs),
              selected: step.id === selectedStepId,
              highlight: highlightIds?.has(step.id) ?? false,
            },
      } satisfies Node;
    });

    // The trigger card sits ABOVE the first step, in its column: it is what
    // happens before everything else, so it reads first.
    const firstColumn = layout.placements.get(workflow.steps[0]?.id ?? "")?.column ?? 0;
    const start: Node = {
      id: "__start",
      type: "trigger",
      zIndex: 1,
      position: { x: firstColumn * COL_PITCH, y: 0 },
      data: {
        summary: scheduleSummary ?? null,
        triggerRef: workflow.triggers?.[0]?.capabilityRef ?? null,
        onEdit: authoring?.onEditTrigger,
      },
    };

    /**
     * The `+` at the end of the flow — where `append` actually puts things.
     *
     * Present with NO steps too, hanging off the trigger: a workflow that has
     * only a trigger had no `+` anywhere and no way to add its first step from
     * the canvas at all, because every other `+` rides on a connection and there
     * were none.
     */
    const last = workflow.steps.at(-1);
    const tailPlacement = last ? layout.placements.get(last.id) : undefined;
    const tail: Node[] = editable
      ? [
          {
            id: "__tail",
            type: "adder",
            draggable: false,
            position: {
              x: (tailPlacement?.column ?? firstColumn) * COL_PITCH,
              y: last ? ((tailPlacement?.depth ?? 0) + 2) * ROW_PITCH : ROW_PITCH,
            },
            data: { onAdd: (at: { x: number; y: number }) => openPicker(null, at) },
          },
        ]
      : [];

    const ghost: Node[] = suggestion
      ? [
          {
            id: "__ghost",
            type: "ghost",
            position: {
              x: firstColumn * COL_PITCH,
              y: (layout.depths + 2) * ROW_PITCH,
            },
            data: { label: suggestion.label, onAdd: suggestion.onAdd },
          },
        ]
      : [];

    return [start, ...placed, ...ghost, ...tail];
  }, [
    workflow.steps,
    workflow.triggers,
    layout,
    setupRequirementRefs,
    suggestion,
    scheduleSummary,
    capabilities,
    authoring,
    editable,
    openPicker,
    selectedStepId,
    highlightIds,
  ]);

  const computedEdges = useMemo<Edge[]>(() => {
    /** Thin, unarrowed, hairline-grey — the reference's treatment. Direction is
     *  carried by the layout (the flow reads downward), so an arrowhead on every
     *  one of six edges only adds ink. */
    const line = { strokeWidth: 1.5, stroke: "var(--color-outline)" };
    /** The invisible hover band around each line. Wider than the default 20 so
     *  that moving from the line onto its own `+` never leaves the band — the
     *  button sits in a layer of its own, so the edge's mouseleave would fire and
     *  take the button away just as you reached for it. */
    const interactionWidth = 32;
    const hasParent = new Set(layout.edges.map((edge) => edge.to));
    const roots = workflow.steps.filter((step) => !hasParent.has(step.id));

    const entry: Edge[] = roots.map((root) => ({
      id: `__start->${root.id}`,
      source: "__start",
      target: root.id,
      type: "insert",
      data: {
        onInsert: editable ? insertBefore : undefined,
        dropActive: dropTarget === root.id,
        hovered: hoveredEdge === `__start->${root.id}`,
      },
      interactionWidth,
      style: line,
    }));

    const pointers: Edge[] = layout.edges.map((edge) => ({
      id: `${edge.from}-${edge.kind}->${edge.to}`,
      type: "insert",
      data: {
        onInsert: editable ? insertBefore : undefined,
        dropActive: dropTarget === edge.to,
        hovered: hoveredEdge === `${edge.from}-${edge.kind}->${edge.to}`,
      },
      interactionWidth,
      source: edge.from,
      // Leave from the matching arm's handle. The name is drawn on the node at
      // that exit point, so the edge itself carries no label.
      sourceHandle: edge.kind === "next" ? undefined : edge.kind,
      target: edge.to,
      style: edge.kind === "else" ? { ...line, strokeDasharray: "4 3" } : line,
    }));

    /** Into the tail `+` — from the last step, or straight from the trigger when
     *  there are no steps yet, so the first one has a line to hang off. */
    const last = workflow.steps.at(-1);
    const toTail: Edge[] = editable
      ? [
          {
            id: `${last?.id ?? "__start"}->__tail`,
            source: last?.id ?? "__start",
            target: "__tail",
            type: "insert",
            data: { dropActive: dropTarget === null },
            style: { ...line, strokeDasharray: "4 4" },
          },
        ]
      : [];

    return [...entry, ...pointers, ...toTail];
  }, [layout, workflow.steps, editable, insertBefore, dropTarget, hoveredEdge]);

  const [nodes, setNodes, onNodesChange] = useNodesState(computedNodes);
  const [edges, setEdges, onEdgesChange] = useEdgesState(computedEdges);

  // Always adopt the freshly computed layout. Positions are DERIVED (the grammar
  // stores none), so the layout is authoritative — and preserving old positions
  // across a recompute is exactly what let an inserted step overlap a neighbour
  // that should have re-flowed down. Re-laying every node out on each change
  // guarantees the gaps hold when a step is added or removed.
  useEffect(() => {
    setNodes(computedNodes);
  }, [computedNodes, setNodes]);
  useEffect(() => setEdges(computedEdges), [computedEdges, setEdges]);

  const { screenToFlowPosition, fitView, getViewport, setViewport, zoomTo } =
    useReactFlow();

  /**
   * Re-frame when the SET of nodes changes.
   *
   * `fitView` as a prop runs once, at mount — and at mount the document has not
   * arrived yet, so it framed the one placeholder node and never looked again.
   * The steps then appeared outside the viewport: a canvas that was empty on
   * screen while holding a full graph in the DOM, with the trigger clipped
   * against the panel edge.
   *
   * Keyed on the node IDS, not their positions, so dragging a card or opening the
   * inspector never yanks the viewport out from under you — only adding, removing
   * or loading steps does.
   */
  const nodeIds = computedNodes.map((node) => node.id).join("|");
  useEffect(() => {
    // After paint: React Flow needs the nodes measured before it can frame them.
    const frame = requestAnimationFrame(async () => {
      // `padding` is a fraction of the VIEWPORT, applied on every side — 0.28
      // left 44% of the pane for the graph, so a five-row flow was squeezed to
      // 0.31 zoom, hit the minZoom floor, overflowed, and had its left edge cut
      // off behind the panel. 0.08 is a margin; it is not a second layout.
      //
      // No minZoom floor here on purpose: a floor that stops fitView from fitting
      // guarantees the overflow it was meant to prevent. Manual zoom keeps its own
      // floor on the ReactFlow element.
      // Fit first to CENTRE the graph, then set a fixed readable zoom — fitView's
      // own zoom shrinks to show every step, which is what made the cards small.
      await fitView({ padding: 0.08, maxZoom: 1, duration: 0 });
      await zoomTo(DEFAULT_ZOOM, { duration: 180 });
    });
    return () => cancelAnimationFrame(frame);
  }, [nodeIds, fitView, zoomTo]);

  /**
   * Re-frame when the CANVAS changes size.
   *
   * Measured, not assumed: on first paint the resizable panel group has not laid
   * out yet, so React Flow observed a 46px-wide container, asked to fit at 0.15
   * zoom, hit the floor at 0.3 and placed the graph at x = -17 — a flow squeezed
   * to a sliver and half-buried under the panel. It never recovered because the
   * node set had not changed since.
   *
   * Also earns its keep afterwards: collapsing the panel (⌘\) hands the canvas
   * another 360px, and the graph should use it.
   */
  /** Fit the graph into the visible part of the canvas — the pane minus whatever
   *  the sheet is covering. */
  const frameGraph = useCallback(async () => {
    if (rightInset <= 0) {
      await fitView({ padding: 0.08, maxZoom: 1, duration: 0 });
      await zoomTo(DEFAULT_ZOOM, { duration: 180 });
      return;
    }
    // AWAITED, and un-animated. `fitView` resolves once it has applied, and
    // reading the viewport without waiting returns the value from before the fit —
    // so the shift was computed from a stale x and went nowhere. Animating the fit
    // is worse still: the animation drives the viewport back over the shift.
    await fitView({ padding: 0.08, maxZoom: 1, duration: 0 });
    const fitted = getViewport();
    // fitView centres on the whole pane; move left by half of what the sheet
    // covers so the flow sits in the middle of the part you can actually see.
    setViewport({ ...fitted, x: fitted.x - rightInset / 2 }, { duration: 180 });
  }, [fitView, getViewport, setViewport, zoomTo, rightInset]);

  useEffect(() => {
    const element = surface.current;
    if (!element) return;
    let framedAt = 0;
    const observer = new ResizeObserver(([entry]) => {
      const width = entry.contentRect.width;
      // Ignore the pre-layout frame, and ignore jitter — re-framing on every
      // pixel of a divider drag would fight the person dragging it.
      if (width < 120 || Math.abs(width - framedAt) < 48) return;
      framedAt = width;
      // The connect popover is anchored in PIXELS, at a point that no longer
      // means anything once the canvas moves — collapsing the panel left it
      // stranded in the corner, detached from the gesture that opened it.
      setConnecting(null);
      requestAnimationFrame(() => void frameGraph());
    });
    observer.observe(element);
    return () => observer.disconnect();
  }, [frameGraph]);

  /**
   * Which gap a drop at this point means.
   *
   * Bands ALONG the flow, not edge midpoints: the flow runs top to bottom, so
   * "between these two" is a question about y. Above a node's middle means before
   * it; past the last node's middle means the end. That makes the whole canvas a
   * drop target with an unambiguous answer everywhere, instead of a set of small
   * hit-areas on the lines.
   */
  const targetForPoint = useCallback(
    (clientX: number, clientY: number): string | null => {
      const point = screenToFlowPosition({ x: clientX, y: clientY });
      const ordered = workflow.steps
        .map((step) => ({
          id: step.id,
          // Column 0 is the trigger card, so a step at depth 0 sits one column
          // along — the same `+ 1` the node positions use.
          middle:
            ((layout.placements.get(step.id)?.depth ?? 0) + 1) * ROW_PITCH +
            NODE_MIN_HEIGHT / 2,
        }))
        .sort((a, b) => a.middle - b.middle);
      // Above a node's middle means "before it"; past the last one means the end.
      return ordered.find((entry) => point.y < entry.middle)?.id ?? null;
    },
    [screenToFlowPosition, workflow.steps, layout],
  );

  const handleDrop = useCallback(
    async (event: React.DragEvent) => {
      event.preventDefault();
      const dragged = readDraggedCapability(event.dataTransfer);
      const target = dropTarget;
      setDropTarget(undefined);
      if (!dragged || !authoring || !pending) return;
      const placement: Placement =
        target === null || target === undefined
          ? null
          : { placement: "before", anchor_step_id: target };
      // Buffered, not persisted: the step renders now from the local doc; Save
      // sends the whole batch. `push` mints the step id so it's referenceable.
      pending.push({
        op: "add_step",
        capability_ref: dragged.capabilityRef,
        name: dragged.label,
        input: {},
        ...(placement ?? {}),
      } as never);
    },
    [authoring, dropTarget, pending],
  );

  /**
   * A step may only read from a step BEFORE it. Referencing a later one is the
   * dangling-reference error the validator rejects, so the connection is refused
   * while you drag rather than after you release — React Flow greys the invalid
   * target for you.
   */
  const canConnect = useCallback(
    (connection: { source?: string | null; target?: string | null }) => {
      const { source, target } = connection;
      if (!source || !target || source === target) return false;
      if (source === "__start") return false;
      const order = workflow.steps.map((step) => step.id);
      const from = order.indexOf(source);
      const to = order.indexOf(target);
      return from !== -1 && to !== -1 && from < to;
    },
    [workflow.steps],
  );

  const handleConnectNodes = useCallback(
    (connection: { source?: string | null; target?: string | null }) => {
      const source = workflow.steps.find((step) => step.id === connection.source);
      const target = workflow.steps.find((step) => step.id === connection.target);
      if (!source || !target) return;
      const box = surface.current?.getBoundingClientRect();
      // Opens where the target node is, not where the pointer ended: the pointer
      // is on the port, and a panel anchored there covers the card you are about
      // to configure.
      const position = layout.placements.get(target.id);
      setConnecting({
        source: source as WorkflowStep,
        target: target as WorkflowStep,
        x: Math.min(
          Math.max((position?.column ?? 0) * COL_PITCH + 40, 12),
          Math.max((box?.width ?? 0) - 332, 12),
        ),
        y: Math.min(
          Math.max(((position?.depth ?? 0) + 1) * ROW_PITCH * 0.5 + 40, 12),
          Math.max((box?.height ?? 0) - 300, 12),
        ),
      });
    },
    [workflow.steps, layout],
  );

  const handleNodeClick = useCallback(
    (_: unknown, node: Node) => {
      // The whole trigger card opens the trigger question, not just the small
      // "Change" link in its corner. Every other card opens its own settings on
      // a click, and a card that looks the same but ignores you reads as broken.
      if (node.type === "trigger") {
        authoring?.onEditTrigger?.();
        return;
      }
      if (node.type !== "step" && node.type !== "condition") return;
      setSelectedId(node.id);
      onSelectStep?.(node.id);
    },
    [onSelectStep, authoring],
  );

  return (
    <div className="flex size-full min-h-0 flex-col bg-surface text-on-surface">
      {missingRequirements.length > 0 ? (
        <div className="flex flex-wrap items-center gap-3 border-b border-outline-variant bg-amber-500/10 px-4 py-2">
          <div className="flex min-w-0 items-center gap-2 text-sm text-on-surface">
            <PlugZap className="size-4 shrink-0 text-amber-500" />
            <span className="truncate">
              {missingRequirements.length} connection
              {missingRequirements.length > 1 ? "s" : ""} needed
            </span>
          </div>
          <div className="flex min-w-0 flex-wrap gap-2">
            {missingRequirements.slice(0, 3).map((requirement) => (
              <Button
 key={requirement.provider_ref}
                size="sm"
                variant="outline"
                disabled={requirement.available === false}
                onClick={() => onConnect?.(requirement.provider_ref)}
              >
                {requirement.available === false ? "Coming soon" : "Connect"}{" "}
                {requirement.label ?? requirement.provider_ref.split(":").pop()}
              </Button>
            ))}
          </div>
        </div>
      ) : null}

      <div
        ref={surface}
        className="relative min-h-0 flex-1"
        onDragOver={
          editable
            ? (event) => {
                if (!event.dataTransfer.types.includes(CAPABILITY_DRAG_TYPE)) return;
                // Both calls are required for a drop to be allowed at all.
                event.preventDefault();
                event.dataTransfer.dropEffect = "copy";
                setDropTarget(targetForPoint(event.clientX, event.clientY));
              }
            : undefined
        }
        onDragLeave={editable ? () => setDropTarget(undefined) : undefined}
        onDrop={editable ? (event) => void handleDrop(event) : undefined}
      >
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={NODE_TYPES}
          edgeTypes={EDGE_TYPES}
          onNodeClick={handleNodeClick}
          onEdgeMouseEnter={(_, edge) => setHoveredEdge(edge.id)}
          onEdgeMouseLeave={() => setHoveredEdge(null)}
          onConnect={editable ? handleConnectNodes : undefined}
          isValidConnection={canConnect}
          connectionLineType={ConnectionLineType.Bezier}
          // Drop tolerance. The port is a 10px dot, which is a small thing to
          // land a pointer on — with the default 20px radius a release a few
          // pixels wide of it silently did nothing. 40 snaps to the nearest port
          // in range, so "near enough" connects.
          connectionRadius={40}
          connectionLineStyle={{ strokeWidth: 1.5, stroke: "var(--color-primary)" }}
          nodesDraggable={false}
          fitView
          fitViewOptions={{ padding: 0.08, maxZoom: 1 }}
          minZoom={0.3}
          panOnScroll
          zoomOnScroll={false}
          panOnDrag
          selectionOnDrag={false}
          proOptions={{ hideAttribution: true }}
          // Ports are draggable only where editing is: the same flag that puts a
          // `+` on every link.
          nodesConnectable={editable}
          className="[&_.react-flow__edge-text]:fill-on-surface-variant [&_.react-flow__edge-text]:text-[11px]"
        >
          <Background variant={BackgroundVariant.Dots} gap={24} size={1.4} />
          <Controls showInteractive={false} className="!shadow-sm" />
        </ReactFlow>

        {/* A drawn connection asks where the data lands. */}
        {connecting && authoring ? (
          <ConnectPopover
            source={connecting.source}
            target={connecting.target}
            at={{ x: connecting.x, y: connecting.y }}
            onDone={() => setConnecting(null)}
            onCancel={() => setConnecting(null)}
          />
        ) : null}

      </div>
    </div>
  );
}

export function FlowCanvas(props: FlowCanvasProps) {
  // ReactFlowProvider so the canvas can later use the store hooks (selection,
  // viewport) from nested editing panels.
  return (
    <ReactFlowProvider>
      <FlowCanvasInner {...props} />
    </ReactFlowProvider>
  );
}

/**
 * What a step card says.
 *
 * The description comes from the catalogue, because the document does not carry
 * one — which is why cards showed a bare capability slug and nothing about what
 * the step does. The status comes from the same fetch: a step whose required
 * fields are empty cannot be "Ready", and until the catalogue answers we say
 * "Checking" rather than guessing in the flattering direction.
 */
function stepData(
  step: WorkflowStep,
  /** The catalogue's answer: the capability, `null` when it has none for this
   *  ref, `undefined` while the lookup is in flight. */
  capability: CapabilityDetail | null | undefined,
  setupRequirementRefs: Set<string>,
) {
  const missing = missingRequiredFields(step, capability ?? undefined);
  return {
    step,
    status: stepVisualStatus(
      step,
      setupRequirementRefs,
      // `null` means the catalogue has nothing to say about this ref, so there
      // are no required fields to be missing — fall back to the connection
      // answer rather than leaving the card on "Checking" for ever.
      capability === undefined ? undefined : missing.length,
    ),
    description: capability?.description ?? detailOf(step),
    detail:
      missing.length > 0
        ? `Needs ${missing.slice(0, 2).join(", ")}${missing.length > 2 ? ` +${missing.length - 2}` : ""}`
        : null,
  };
}

// ─── helpers shared with the old canvas ─────────────────────────────────────

function isCondition(step: WorkflowStep): boolean {
  const ref = step.capabilityRef ?? "";
  return (
    ref.startsWith("logic.condition") ||
    step.category === "logic" ||
    step.then != null ||
    step.else != null
  );
}

function detailOf(step: WorkflowStep): string | null {
  if (step.capabilityRef || step.action) {
    return (
      step.purpose ??
      step.action ??
      step.provider ??
      step.category ??
      step.kind ??
      null
    );
  }
  const count = step.substeps?.length ?? 0;
  return count > 1 ? `${count} internal actions` : null;
}

const OPERATOR_LABEL: Record<string, string> = {
  equals: "=",
  not_equals: "≠",
  greater_than: ">",
  greater_or_equal: "≥",
  less_than: "<",
  less_or_equal: "≤",
  contains: "contains",
  not_contains: "does not contain",
  starts_with: "starts with",
  ends_with: "ends with",
  matches: "matches",
  before: "before",
  after: "after",
  is_true: "is true",
  is_false: "is false",
  is_empty: "is empty",
  is_not_empty: "is not empty",
  exists: "exists",
  not_exists: "does not exist",
};

/** `{{$.steps.read.output.count}}` → `read count`; a literal renders as itself. */
function describeOperand(value: unknown): string {
  if (typeof value !== "string") return JSON.stringify(value) ?? String(value);
  const token = value.match(/^\{\{\s*\$\.(.+?)\s*\}\}$/);
  if (!token) return value;
  return token[1]
    .replace(/^steps\./, "")
    .replace(/\.output\./, " ")
    .replace(/^inputs\./, "");
}

function describeCondition(step: WorkflowStep): string {
  return describeConditionNode(step.input) ?? "Runs the branch that matches";
}

function describeConditionNode(node: unknown, depth = 0): string | undefined {
  if (!node || typeof node !== "object" || Array.isArray(node))
    return undefined;
  const tree = node as Record<string, unknown>;

  for (const [key, joiner] of [
    ["and", " and "],
    ["or", " or "],
  ] as const) {
    if (Array.isArray(tree[key])) {
      const parts = (tree[key] as unknown[])
        .map((child) => describeConditionNode(child, depth + 1))
        .filter(Boolean);
      if (!parts.length) return undefined;
      const joined = parts.join(joiner);
      return depth ? `(${joined})` : joined;
    }
  }
  if (tree.not) {
    const inner = describeConditionNode(tree.not, depth + 1);
    return inner && `not ${inner}`;
  }

  const operator =
    typeof tree.operator === "string" ? tree.operator : undefined;
  if (!operator) return undefined;
  const label = OPERATOR_LABEL[operator] ?? operator.replace(/_/g, " ");
  const left = describeOperand(tree.left);
  return "right" in tree
    ? `${left} ${label} ${describeOperand(tree.right)}`
    : `${left} ${label}`;
}
