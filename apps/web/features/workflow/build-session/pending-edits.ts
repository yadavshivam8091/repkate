"use client"

import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import {
  workflowKind,
  type AgentSpec,
  type WorkflowJson,
  type WorkflowStep,
  type WorkflowTrigger,
} from "@/lib/sdk/contract/workflow-json"

/**
 * The client's copy of the server's authoring grammar.
 *
 * Every function here mirrors, one-for-one, a function in the backend's
 * `workflow_service/authoring/deterministic.py`, so a batch applied locally
 * produces the SAME document the server produces when that same batch is sent to
 * `POST /workflows/operations` on Save. The whole point of "save on Save" is that
 * the canvas shows your edits before they are persisted — that only holds if the
 * two implementations agree.
 *
 * Why this is safe (and not the dual-grammar trap it looks like): the server's
 * ops are "deliberately dumb". `append_step` inserts into the `steps` array by
 * index and NEVER writes flow pointers (`next`/`then`/`else`); remove pops;
 * replace/rename keep the id and position. There is no graph-splicing to drift
 * on — order is array order, which `layoutSteps` renders identically. If the
 * server grammar ever grows real pointer logic, THIS is the file that has to grow
 * with it.
 */

/** Slug a preferred id the way the server does, unique against ids already
 *  taken. Mirrors `_unique_step_id`. Ids are referenced by other steps, so the
 *  id the client picks here MUST be the id the server will pick from the same
 *  `step_id` — otherwise a same-batch reference lands on nothing. */
export function uniqueStepId(
  taken: Array<{ id?: string | null }>,
  preferred: string,
): string {
  const base =
    preferred
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, "_")
      .replace(/^_+|_+$/g, "") || "step"
  const used = new Set(taken.map((entry) => String(entry.id ?? "")))
  if (!used.has(base)) return base
  for (let n = 2; n < 1000; n += 1) {
    const candidate = `${base}_${n}`
    if (!used.has(candidate)) return candidate
  }
  return `${base}_${Date.now()}`
}

/** The default display name the server derives from an id — `send_invoice` →
 *  "Send Invoice". Mirrors `append_step`'s `chosen.replace("_", " ").title()`. */
function titleize(id: string): string {
  return id
    .split("_")
    .filter(Boolean)
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ")
}

/** The id a client-side `add_step` should carry, given the current doc. Exposed
 *  so a call-site can stamp the id onto its op BEFORE pushing — the server is
 *  told the same id, and any following op in the batch can reference it. */
export function plannedStepId(doc: WorkflowJson, op: AddStepOp): string {
  const preferred = op.step_id || op.capability_ref.split(".").pop() || "step"
  return uniqueStepId(doc.steps ?? [], preferred)
}

/** Exact id (case-insensitive), then a name substring — mirrors
 *  `_resolve_step_index`. Returns -1 rather than throwing; the caller decides. */
function resolveIndex(steps: WorkflowStep[], stepId: string): number {
  const needle = stepId.toLowerCase()
  for (let i = 0; i < steps.length; i += 1) {
    const step = steps[i]
    const id = String(step.id ?? "").toLowerCase()
    const name = String(step.name ?? "").toLowerCase()
    if (id === needle || (needle && name.includes(needle))) return i
  }
  return -1
}

type AddStepOp = Extract<WorkflowOperation, { op: "add_step" }>

/** The agent half of a document, created on first write. Receiving an agent op
 *  is itself the proof of what this document is, so `schemaVersion` is stamped
 *  here too — otherwise the first buffered edit would render into the canvas it
 *  just stopped being. */
function agentOf(doc: WorkflowJson): AgentSpec {
  doc.schemaVersion = "agent_workflow.v1"
  return (doc.agent ??= {})
}

/** Apply ONE operation to a document, returning a new document. Throws on the
 *  same conditions the server rejects (unknown step, last-step removal, etc.) so
 *  a caller can drop an op that the server would also refuse. */
export function applyOp(doc: WorkflowJson, op: WorkflowOperation): WorkflowJson {
  const next: WorkflowJson = structuredClone(doc)
  const steps = (next.steps ??= [])

  switch (op.op) {
    case "add_step": {
      const id = plannedStepId(next, op)
      const step: WorkflowStep = {
        id,
        name: op.name || titleize(id),
        capabilityRef: op.capability_ref,
        input: { ...(op.input ?? {}) },
      }
      // `placement`/`anchor_step_id` mirror append_step's after/before/append.
      const anchor = op.anchor_step_id ?? undefined
      if (op.placement === "after" && anchor) {
        const at = resolveIndex(steps, anchor)
        steps.splice(at < 0 ? steps.length : at + 1, 0, step)
      } else if (op.placement === "before" && anchor) {
        const at = resolveIndex(steps, anchor)
        steps.splice(at < 0 ? steps.length : at, 0, step)
      } else {
        steps.push(step)
      }
      return next
    }
    case "remove_step": {
      if (steps.length <= 1) throw new Error("cannot remove the only step")
      const at = resolveIndex(steps, op.step_id)
      if (at < 0) throw new Error(`step '${op.step_id}' not found`)
      steps.splice(at, 1)
      return next
    }
    case "replace_step": {
      const at = resolveIndex(steps, op.step_id)
      if (at < 0) throw new Error(`step '${op.step_id}' not found`)
      const step = steps[at]
      step.capabilityRef = op.capability_ref
      step.input = { ...(op.input ?? {}) }
      delete step.output
      if (op.name != null) step.name = op.name
      return next
    }
    case "rename_step": {
      const at = resolveIndex(steps, op.step_id)
      if (at < 0) throw new Error(`step '${op.step_id}' not found`)
      steps[at].name = op.name
      return next
    }
    case "update_step_input": {
      const at = resolveIndex(steps, op.step_id)
      if (at < 0) throw new Error(`step '${op.step_id}' not found`)
      const input = (steps[at].input ??= {})
      for (const [key, value] of Object.entries(op.set ?? {})) input[key] = value
      for (const key of op.remove ?? []) delete input[key]
      return next
    }
    case "add_trigger": {
      const triggers = (next.triggers ??= [])
      // Mirrors the server: replace_all CHANGES the trigger (drops every one);
      // replace_existing only swaps a same-capabilityRef trigger.
      if (op.replace_all) {
        next.triggers = []
      } else if (op.replace_existing ?? true) {
        next.triggers = triggers.filter((t) => t.capabilityRef !== op.capability_ref)
      }
      const id = uniqueStepId(next.triggers ?? [], op.capability_ref.split(".").pop() || "trigger")
      const trigger: WorkflowTrigger = {
        id,
        capabilityRef: op.capability_ref,
        input: { ...(op.input ?? {}) },
      }
      ;(next.triggers ??= []).push(trigger)
      return next
    }
    case "set_instructions": {
      agentOf(next).instructions = op.instructions
      return next
    }
    case "grant_tool": {
      const agent = agentOf(next)
      const tools = (agent.tools ??= [])
      const at = tools.findIndex((tool) => tool.capability_ref === op.capability_ref)
      // Granting the same thing twice is not two grants — it re-states the one
      // that is already there, which is how a pinned value gets changed.
      const granted = {
        capability_ref: op.capability_ref,
        name: op.name ?? null,
        pinned_input: { ...(op.pinned_input ?? {}) },
      }
      if (at >= 0) tools[at] = { ...tools[at], ...granted }
      else tools.push(granted)
      return next
    }
    case "revoke_tool": {
      const agent = agentOf(next)
      agent.tools = (agent.tools ?? []).filter(
        (tool) => tool.capability_ref !== op.capability_ref,
      )
      // An "ask first" for something it can no longer use is a rule about
      // nothing, and would come back the moment the tool was granted again.
      agent.approvals = (agent.approvals ?? []).filter(
        (ref) => ref !== op.capability_ref,
      )
      return next
    }
    case "require_approval_for": {
      const agent = agentOf(next)
      const approvals = (agent.approvals ??= [])
      if (!approvals.includes(op.capability_ref)) approvals.push(op.capability_ref)
      return next
    }
    case "clear_approval_for": {
      const agent = agentOf(next)
      agent.approvals = (agent.approvals ?? []).filter(
        (ref) => ref !== op.capability_ref,
      )
      return next
    }
    case "set_limits": {
      const limits = (agentOf(next).limits ??= {})
      // Only the keys the op actually carries: the op is a partial, so an absent
      // one means "leave it", not "clear it".
      if (op.max_steps !== undefined) limits.max_steps = op.max_steps
      if (op.max_spend_usd !== undefined) limits.max_spend_usd = op.max_spend_usd
      if (op.deadline_sec !== undefined) limits.deadline_sec = op.deadline_sec
      if (op.approval_timeout_sec !== undefined)
        limits.approval_timeout_sec = op.approval_timeout_sec
      return next
    }
    case "set_output_shape": {
      agentOf(next).output_schema = op.output_schema
      return next
    }
    case "rename_workflow": {
      next.name = op.name
      return next
    }
    case "set_workflow_input": {
      const spec = (next.inputs ?? []).find((i) => i.name === op.name)
      if (!spec) throw new Error(`input '${op.name}' not found`)
      spec.default = op.value
      return next
    }
    case "declare_workflow_input": {
      const inputs = (next.inputs ??= [])
      if (inputs.some((i) => i.name === op.name)) throw new Error(`input '${op.name}' exists`)
      inputs.push({
        name: op.name,
        type: op.type,
        kind: op.kind ?? undefined,
        required: op.required,
        label: op.label ?? undefined,
        description: op.description ?? undefined,
        default: op.default,
      })
      return next
    }
    default:
      return next
  }
}

/**
 * Apply a batch, dropping (not throwing on) any op the server would also refuse.
 *
 * A pending buffer can briefly hold an op that no longer applies — you removed a
 * step, then an older field-edit for it is still queued. Rather than crash the
 * render, the offending op is skipped; the same op sent to the server on Save
 * would be rejected there too, which is where the user is told. Rendering is best
 * effort; Save is the source of truth.
 */
export function applyOpsLocally(
  base: WorkflowJson,
  ops: WorkflowOperation[],
): WorkflowJson {
  let doc = base
  for (const op of ops) {
    try {
      doc = applyOp(doc, op)
    } catch {
      // Skip an op that doesn't apply to the current doc — see docstring.
    }
  }
  return doc
}

/** Assert-based self-check. Not wired into any runner — run with
 *  `npx tsx <this file's dir>/pending-edits.selfcheck.ts`. Kept tiny and honest:
 *  it fails loudly if the reducer stops matching the cases it claims to. */
export function runPendingEditsSelfCheck(): void {
  const assert = (cond: boolean, msg: string) => {
    if (!cond) throw new Error(`pending-edits self-check failed: ${msg}`)
  }
  const empty: WorkflowJson = {
    schemaVersion: "workflow.v1",
    workflowId: "wf",
    version: "1",
    steps: [],
  }

  // add_step: id derived from capability_ref's last segment, titleized name.
  let d = applyOp(empty, {
    op: "add_step",
    capability_ref: "stripe.invoice.create_invoice",
    input: {},
  })
  assert(d.steps.length === 1, "add: one step")
  assert(d.steps[0].id === "create_invoice", `add: id slug, got ${d.steps[0].id}`)
  assert(d.steps[0].name === "Create Invoice", `add: titleized name, got ${d.steps[0].name}`)

  // add_step collision → _2 suffix, matching _unique_step_id.
  d = applyOp(d, { op: "add_step", capability_ref: "x.y.create_invoice", input: {} })
  assert(d.steps[1].id === "create_invoice_2", `collision: got ${d.steps[1].id}`)

  // placement before/after by anchor.
  d = applyOp(d, {
    op: "add_step",
    capability_ref: "a.b.notify",
    placement: "before",
    anchor_step_id: "create_invoice_2",
    input: {},
  })
  assert(d.steps[1].id === "notify", `before: notify at index 1, order ${d.steps.map((s) => s.id)}`)

  // client-predicted id: caller stamps step_id, reducer honors it verbatim.
  d = applyOp(empty, {
    op: "add_step",
    capability_ref: "a.b.c",
    step_id: "wait_payment",
    input: {},
  } as WorkflowOperation)
  assert(d.steps[0].id === "wait_payment", `explicit step_id honored, got ${d.steps[0].id}`)

  // update_step_input set + remove.
  d = applyOp(d, {
    op: "update_step_input",
    step_id: "wait_payment",
    set: { to: "{{$.steps.a.output.result}}", subject: "Hi" },
  } as WorkflowOperation)
  assert(d.steps[0].input?.to != null && d.steps[0].input?.subject === "Hi", "update: set two fields")
  d = applyOp(d, { op: "update_step_input", step_id: "wait_payment", remove: ["subject"] } as WorkflowOperation)
  assert(d.steps[0].input?.subject === undefined, "update: removed field gone")
  assert(d.steps[0].input?.to != null, "update: other field kept")

  // remove refuses the last step, mirroring the server.
  let threw = false
  try {
    applyOp(d, { op: "remove_step", step_id: "wait_payment" })
  } catch {
    threw = true
  }
  assert(threw, "remove: last step refused")

  // rename_step keeps id, changes name.
  d = applyOp(d, { op: "rename_step", step_id: "wait_payment", name: "Hold for payment" })
  assert(d.steps[0].id === "wait_payment" && d.steps[0].name === "Hold for payment", "rename: name only")

  // replace_step swaps capability, drops output, keeps position.
  d.steps[0].output = { result: "string" }
  d = applyOp(d, { op: "replace_step", step_id: "wait_payment", capability_ref: "z.z.other", input: {} })
  assert(d.steps[0].capabilityRef === "z.z.other" && d.steps[0].output === undefined, "replace: swapped, output dropped")

  // add_trigger replace_existing swaps same capabilityRef.
  let t = applyOp(empty, { op: "add_trigger", capability_ref: "cron.schedule", input: { cron: "a" } })
  t = applyOp(t, { op: "add_trigger", capability_ref: "cron.schedule", input: { cron: "b" } })
  assert((t.triggers?.length ?? 0) === 1, "trigger: same capabilityRef replaced")
  assert(t.triggers?.[0].input?.cron === "b", "trigger: latest wins")

  // add_trigger replace_all CHANGES the trigger — different kind doesn't stack.
  t = applyOp(t, { op: "add_trigger", capability_ref: "gmail.new_email", replace_all: true, input: {} })
  assert((t.triggers?.length ?? 0) === 1, "trigger: replace_all drops the old kind")
  assert(t.triggers?.[0].capabilityRef === "gmail.new_email", "trigger: new kind wins")

  // Agent grammar: grant is idempotent per ref, revoke takes its "ask first"
  // with it, and a document that receives one becomes an agent workflow.
  let a = applyOp(empty, { op: "set_instructions", instructions: "Read supplier email." })
  assert(
    workflowKind(a) === "agent_workflow",
    "agent: schemaVersion stamped by the first agent op",
  )
  assert(a.agent?.instructions === "Read supplier email.", "agent: instructions written")
  a = applyOp(a, { op: "grant_tool", capability_ref: "connector.gmail.send", name: "Gmail" })
  a = applyOp(a, { op: "grant_tool", capability_ref: "connector.gmail.send", name: "Your Gmail" })
  assert(a.agent?.tools?.length === 1, "agent: same ref granted twice is one grant")
  assert(a.agent?.tools?.[0].name === "Your Gmail", "agent: re-granting restates it")
  a = applyOp(a, { op: "require_approval_for", capability_ref: "connector.gmail.send" })
  a = applyOp(a, { op: "require_approval_for", capability_ref: "connector.gmail.send" })
  assert(a.agent?.approvals?.length === 1, "agent: approval is a set, not a list")
  a = applyOp(a, { op: "revoke_tool", capability_ref: "connector.gmail.send" })
  assert((a.agent?.tools?.length ?? 0) === 0, "agent: revoke drops the tool")
  assert((a.agent?.approvals?.length ?? 0) === 0, "agent: revoke drops its approval too")
  a = applyOp(a, { op: "set_limits", max_steps: 12 })
  a = applyOp(a, { op: "set_limits", max_spend_usd: 5 })
  assert(a.agent?.limits?.max_steps === 12, "agent: absent limit key means leave it")
  assert(a.agent?.limits?.max_spend_usd === 5, "agent: present limit key is written")

  // applyOpsLocally skips an op that no longer applies instead of throwing.
  const seq = applyOpsLocally(empty, [
    { op: "add_step", capability_ref: "a.b.one", input: {} },
    { op: "add_step", capability_ref: "a.b.two", input: {} },
    { op: "update_step_input", step_id: "ghost", set: { x: 1 } } as WorkflowOperation, // no such step → skipped
  ])
  assert(seq.steps.length === 2, "batch: bad op skipped, good ops kept")

  console.log("pending-edits self-check passed")
}
