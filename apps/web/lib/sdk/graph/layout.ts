/**
 * Workflow graph layout — pointer graph in, integer grid out.
 *
 * Layered (Sugiyama-style) rather than a recursive tree walk, because direct
 * node editing lets a user point `next` anywhere: the result is an arbitrary
 * DAG, and a tree algorithm has no answer for a cross-link. Layering handles
 * any shape, and degrades to a single column when there are no pointers at all.
 *
 * Guarantees, which the caller relies on:
 *  - columns and depths are integers
 *  - two nodes never share a (depth, column) cell
 *  - output is deterministic for a given input
 *  - every step is placed, including ones nothing points at
 */

export type PointerStep = {
  id: string
  next?: string | null
  then?: string | null
  else?: string | null
}

export type EdgeKind = "next" | "then" | "else"

export type GraphEdge = { from: string; to: string; kind: EdgeKind }

export type Placement = { depth: number; column: number }

export type GraphLayout = {
  placements: Map<string, Placement>
  edges: GraphEdge[]
  /** Total columns used, so the canvas can size itself. */
  columns: number
  /** Deepest row index. */
  depths: number
}

/** Pointer edges, target-checked. `then` first so it lays out left of `else`. */
function pointerEdges(steps: PointerStep[]): GraphEdge[] {
  const ids = new Set(steps.map((step) => step.id))
  return steps.flatMap((step) =>
    (
      [
        [step.then, "then"],
        [step.next, "next"],
        [step.else, "else"],
      ] as const
    )
      .filter(([to]) => to && ids.has(to) && to !== step.id)
      .map(([to, kind]) => ({ from: step.id, to: to as string, kind })),
  )
}

/**
 * The edges to lay out: real pointers, plus array adjacency for every step no
 * pointer reaches.
 *
 * Array order IS execution order — `build_plan` compiles ops straight from the
 * document's `steps` array, so step 5 runs after step 4 whether or not it reads
 * step 4's output. Pointers describe DATA flow, which is a subset.
 *
 * The fallback used to be all-or-nothing: adjacency only when a document had
 * *zero* pointers. Catalogued templates have one or two among a dozen steps, so
 * the other ten had no parent, every one of them was a root at depth 0, and the
 * canvas laid them out side by side in a row thousands of pixels wide — which
 * `fitView` cannot zoom out far enough to show. The canvas rendered "nothing"
 * for most of the catalogue because of this branch.
 */
function graphEdges(steps: PointerStep[]): GraphEdge[] {
  const pointed = pointerEdges(steps)
  const reached = new Set(pointed.map((edge) => edge.to))
  const sequential = steps.slice(1).flatMap((step, index) =>
    reached.has(step.id)
      ? []
      : [{ from: steps[index].id, to: step.id, kind: "next" as const }],
  )
  return [...pointed, ...sequential]
}

/** Longest path from a root. Iteration-capped so a cycle can't hang the UI. */
function depthsOf(steps: PointerStep[], edges: GraphEdge[]): Map<string, number> {
  const parents = new Map<string, string[]>()
  for (const edge of edges) parents.set(edge.to, [...(parents.get(edge.to) ?? []), edge.from])

  const depth = new Map<string, number>()
  for (const step of steps) if (!parents.has(step.id)) depth.set(step.id, 0)

  for (let pass = 0; pass <= steps.length; pass += 1) {
    let changed = false
    for (const step of steps) {
      const incoming = parents.get(step.id)
      if (!incoming) continue
      const known = incoming.filter((from) => depth.has(from))
      if (known.length === 0) continue
      const next = Math.max(...known.map((from) => depth.get(from)! + 1))
      if (depth.get(step.id) !== next) {
        depth.set(step.id, next)
        changed = true
      }
    }
    if (!changed) break
  }
  // A node in a cycle never settles above; park it below everything placed so
  // far rather than dropping it — it still exists and still runs.
  let floor = Math.max(0, ...[...depth.values()]) + 1
  for (const step of steps) if (!depth.has(step.id)) depth.set(step.id, floor++)
  return depth
}

/** Visit order from the roots, `then` before `else`, for a stable left-to-right. */
function visitOrder(steps: PointerStep[], edges: GraphEdge[]): Map<string, number> {
  const children = new Map<string, GraphEdge[]>()
  for (const edge of edges) children.set(edge.from, [...(children.get(edge.from) ?? []), edge])
  const hasParent = new Set(edges.map((edge) => edge.to))

  const order = new Map<string, number>()
  let counter = 0
  const walk = (id: string) => {
    if (order.has(id)) return
    order.set(id, counter++)
    for (const edge of children.get(id) ?? []) walk(edge.to)
  }
  for (const step of steps) if (!hasParent.has(step.id)) walk(step.id)
  for (const step of steps) walk(step.id) // anything unreachable still gets a slot
  return order
}

export function layoutSteps(steps: PointerStep[]): GraphLayout {
  if (steps.length === 0) {
    return { placements: new Map(), edges: [], columns: 0, depths: 0 }
  }

  const edges = graphEdges(steps)
  const depth = depthsOf(steps, edges)
  const order = visitOrder(steps, edges)

  const parents = new Map<string, string[]>()
  for (const edge of edges) parents.set(edge.to, [...(parents.get(edge.to) ?? []), edge.from])

  const byDepth = new Map<number, string[]>()
  for (const step of steps) {
    const row = depth.get(step.id)!
    byDepth.set(row, [...(byDepth.get(row) ?? []), step.id])
  }

  const rows = [...byDepth.keys()].sort((a, b) => a - b)
  const column = assignColumns(steps, edges, depth, byDepth, rows, order)

  const placements = new Map<string, Placement>()
  for (const step of steps) {
    placements.set(step.id, { depth: depth.get(step.id)!, column: column.get(step.id)! })
  }
  return {
    placements,
    edges,
    columns: Math.max(...[...column.values()]) + 1,
    depths: Math.max(...rows) + 1,
  }
}

/** Everything reachable from `start`, following edges forward. */
function reachableFrom(start: string, children: Map<string, string[]>): Set<string> {
  const seen = new Set<string>()
  const stack = [start]
  while (stack.length > 0) {
    const id = stack.pop()!
    if (seen.has(id)) continue
    seen.add(id)
    stack.push(...(children.get(id) ?? []))
  }
  return seen
}

/**
 * Columns from BRANCH MEMBERSHIP, not row competition.
 *
 * Two arms of an if/else usually have different lengths, so they never share a
 * row — packing a row alone would leave them stacked in one column, drawing a
 * fork as a straight line. Instead each fork pushes the steps that only its
 * `then` can reach to the left, and only its `else` can reach to the right.
 * Steps BOTH arms reach are the merge and stay on the fork's own column.
 */
function assignColumns(
  steps: PointerStep[],
  edges: GraphEdge[],
  depth: Map<string, number>,
  byDepth: Map<number, string[]>,
  rows: number[],
  order: Map<string, number>,
): Map<string, number> {
  const children = new Map<string, string[]>()
  for (const edge of edges) children.set(edge.from, [...(children.get(edge.from) ?? []), edge.to])

  const hint = new Map<string, number>(steps.map((step) => [step.id, 0]))
  const forks = steps
    .filter((step) => (children.get(step.id) ?? []).length > 1)
    .sort((a, b) => depth.get(a.id)! - depth.get(b.id)!)

  // Shallowest fork first, so an inner branch shifts relative to the outer one
  // it already sits inside.
  for (const fork of forks) {
    const outgoing = edges.filter((edge) => edge.from === fork.id)
    const left = outgoing.find((edge) => edge.kind === "then")
    const right = outgoing.find((edge) => edge.kind === "else")
    if (!left && !right) continue
    const leftReach = left ? reachableFrom(left.to, children) : new Set<string>()
    const rightReach = right ? reachableFrom(right.to, children) : new Set<string>()
    for (const id of leftReach) if (!rightReach.has(id)) hint.set(id, hint.get(id)! - 1)
    for (const id of rightReach) if (!leftReach.has(id)) hint.set(id, hint.get(id)! + 1)
  }

  // Rank distinct hints into 0..n-1 so columns are integers AND comparable
  // across rows — per-row packing alone would let the spine drift sideways.
  const ranks = [...new Set(hint.values())].sort((a, b) => a - b)
  const rankOf = new Map(ranks.map((value, index) => [value, index]))
  const column = new Map<string, number>(
    steps.map((step) => [step.id, rankOf.get(hint.get(step.id)!)!]),
  )

  // Two steps can still land on one cell (an orphan, or a shape editing
  // produced). Nudge right until free — order keeps it deterministic.
  for (const row of rows) {
    const taken = new Set<number>()
    const occupants = [...byDepth.get(row)!].sort(
      (a, b) => column.get(a)! - column.get(b)! || order.get(a)! - order.get(b)!,
    )
    for (const id of occupants) {
      let slot = column.get(id)!
      while (taken.has(slot)) slot += 1
      column.set(id, slot)
      taken.add(slot)
    }
  }
  return column
}


