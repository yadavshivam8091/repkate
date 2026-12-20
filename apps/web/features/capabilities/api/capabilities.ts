"use client"

import { apiGet } from "@/lib/api/client"

/** A capability the user can @-mention / invoke (mirrors the backend catalog). */
export type CapabilityRef = {
  id: string
  /** The row's place in the catalogue TREE, e.g. `connector_ref:tally:balance_sheet`.
   *  Good for grouping and display; NOT what the server accepts as a capability. */
  ref: string
  /** The invokable capability, e.g. `connector.tally.balance_sheet`. Only rows
   *  with `kind: "action"` carry one — a provider or group has nothing to run,
   *  and passing its tree ref where a capability is expected is rejected as an
   *  unknown capability. */
  capabilityRef: string
  label: string
  group: string
  kind: "provider" | "group" | "action" | string
}

/** GET /api/v1/capabilities — the capability catalog.
 *
 *  The endpoint answers `Page<CapabilityOut>` — `{ items, next_cursor }` — not a
 *  bare array. This read `items.map(...)` on the page object, threw, and the
 *  catch below turned it into an empty catalogue: the @-mention typeahead and
 *  the action picker had nothing in them and said so politely, which is why it
 *  went unnoticed. Accepts either shape so a plain array keeps working.
 */
export async function getCapabilities(): Promise<CapabilityRef[]> {
  try {
    const payload = await apiGet<unknown>("/api/v1/capabilities")
    const items = Array.isArray(payload)
      ? payload
      : ((payload as { items?: unknown[] } | null)?.items ?? [])
    return items.map(normalizeCapability).filter((item) => item.label)
  } catch {
    return []
  }
}

/** Prefix match on label/group/ref for the mention typeahead. */
export function filterCapabilities(items: CapabilityRef[], query: string): CapabilityRef[] {
  const q = query.trim().toLowerCase()
  if (!q) return items
  return items.filter(
    (c) =>
      safeLower(c.label).startsWith(q) ||
      safeLower(c.group).startsWith(q) ||
      safeLower(c.ref).startsWith(q),
  )
}

function normalizeCapability(item: unknown): CapabilityRef {
  const row = (item ?? {}) as Record<string, unknown>
  const ref = stringValue(row.ref) || stringValue(row.capability) || stringValue(row.id)
  const label =
    stringValue(row.label) ||
    stringValue(row.display_name) ||
    titleFromRef(ref) ||
    stringValue(row.id)
  return {
    id: stringValue(row.id) || ref || label,
    ref,
    capabilityRef: stringValue(row.capability_ref) || stringValue(row.capabilityRef),
    label,
    group: stringValue(row.group) || groupFromRef(ref),
    kind: stringValue(row.kind) || "action",
  }
}

function stringValue(value: unknown): string {
  return typeof value === "string" ? value : ""
}

function safeLower(value: unknown): string {
  return stringValue(value).toLowerCase()
}

function groupFromRef(ref: string): string {
  const parts = ref.split(":").filter(Boolean)
  if (parts.length >= 2) return titleFromRef(parts[1])
  const dotted = ref.split(".").filter(Boolean)
  if (dotted.length >= 2) return titleFromRef(dotted[0])
  return "Capabilities"
}

function titleFromRef(value: string): string {
  return value
    .split(/[:._-]+/)
    .filter(Boolean)
    .map((part) => part.slice(0, 1).toUpperCase() + part.slice(1))
    .join(" ")
}
