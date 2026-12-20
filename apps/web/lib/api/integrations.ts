import { apiGet } from "@/lib/api/client"
import type { ConnectionCardStatusKey } from "@/lib/status"

export type IntegrationStatus = ConnectionCardStatusKey
/** Free-form: the catalog owns the vocabulary ("AI / ML", "Forms & Surveys",
 *  "CRM", …) and adding one there must not require a frontend release. */
export type IntegrationCategory = string

export type ConnectionType = "guided_login" | "oauth" | "credential" | "basic_auth" | "platform" | null

export type Integration = {
  id: string
  ref: string       // e.g. "connector_ref:gmail" — needed for OAuth initiate
  connector: string // e.g. "gmail" — generic connection engine route segment
  name: string
  description: string
  category: IntegrationCategory
  status: IntegrationStatus
  icon: string
  iconUrl: string | null
  connectionType: ConnectionType
  /** "f1" (top), "f2", "f3", or null. Display order only; the server applies it. */
  featuredTier: string | null
  /** Long-form copy for the detail view; falls back to `description`. */
  longDescription: string
}

export type IntegrationsData = { items: Integration[] }

/** Ordering (connected → f1 → f2 → f3 → untiered) is the SERVER's job.
 *
 *  It has to be: the list is paged, and only the server sees the whole filtered
 *  set. Ranking a page in the browser reorders it relative to pages not fetched
 *  yet, which is how a top-tier connector ended up below an alphabetically
 *  earlier one. Callers render the order they are given. */

type CapabilityOut = {
  id: string
  ref: string
  /** `category.provider.action` — the identity `workflow_json` stores and the
   *  validator resolves. Empty on provider rows, which are a browsing folder. */
  capability_ref: string
  kind: "provider" | "group" | "action"
  label: string
  description: string
  invokable: boolean
  requires_connection: boolean
  connection_type: string | null  // always set on provider rows
  status: "connected" | "needs_connect" | "coming_soon" | "not_required"
  connect: { provider_ref: string; connection_type?: string | null } | null
  icon_url: string | null
  show_on_ui: boolean
  featured_tier: string | null
  display_category: string | null
  long_description: string | null
}

type CapabilityPage = { items: CapabilityOut[]; next_cursor: string | null }

export type IntegrationsPage = { items: Integration[]; nextCursor: string | null }

/**
 * One page of curated connectors.
 *
 * Filtering and paging happen server-side: the full catalog is ~8,300 rows /
 * 6 MB, of which this screen renders ~50, so asking for everything and slicing
 * in the browser downloaded three orders of magnitude more than it displayed.
 */
export async function getIntegrationsPage(
  { cursor, search, limit = 40 }: { cursor?: string | null; search?: string; limit?: number } = {},
): Promise<IntegrationsPage> {
  const page = await apiGet<CapabilityPage>("/api/v1/capabilities", {
    params: {
      kind: "provider",
      visible_only: "true",
      limit,
      cursor: cursor ?? undefined,
      search: search?.trim() || undefined,
    },
  })
  return { items: page.items.map(toIntegration), nextCursor: page.next_cursor }
}

export async function getIntegrations(): Promise<IntegrationsData> {
  const page = await apiGet<CapabilityPage>("/api/v1/capabilities", {
    params: { kind: "provider", visible_only: "true", limit: 200 },
  })
  // Already ranked by the server (see the ordering note above).
  return { items: page.items.map(toIntegration) }
}

function toIntegration(c: CapabilityOut): Integration {
  return {
    id: c.id,
    ref: c.ref,
    connector: connectorFromRef(c.ref),
    name: c.label,
    description: c.description,
    // The catalog is authoritative; every visible provider carries one.
    category: c.display_category ?? "Other",
    status:
      c.status === "connected"
        ? "connected"
        : c.status === "coming_soon"
          ? "coming_soon"
          : c.status === "not_required"
            ? "not_required"
            : "not_connected",
    icon: c.id,
    iconUrl: c.icon_url,
    connectionType: c.ref.startsWith("platform_ref:")
      ? "platform"
      : (c.connection_type as ConnectionType) ?? null,
    featuredTier: c.featured_tier,
    longDescription: c.long_description ?? c.description,
  }
}

export type ConnectorCapability = {
  id: string
  label: string
  description: string
  /** The identity a step/trigger is authored with — absent on browsing-only
   *  rows, which cannot be added and are filtered out where adding is the point. */
  capabilityRef: string | null
}

/** The individual actions (or trigger events) a connector exposes — capability
 *  rows nested under this provider's ref, e.g. "connector_ref:slack:send_message"
 *  under "connector_ref:slack". Stage two of the add-a-step panel, and the
 *  preview before connecting. */
export async function getConnectorCapabilities(
  providerRef: string,
  { kind = "action" }: { kind?: "action" | "trigger" } = {},
): Promise<ConnectorCapability[]> {
  // Server-side `parent_ref` instead of downloading all 7,500 action rows to
  // keep the handful nested under one provider.
  const page = await apiGet<CapabilityPage>("/api/v1/capabilities", {
    params: { kind, parent_ref: providerRef, limit: 200 },
  })
  return page.items.map((c) => ({
    id: c.id,
    label: c.label,
    description: c.description,
    capabilityRef: c.capability_ref || null,
  }))
}

function connectorFromRef(ref: string): string {
  // ActivePieces refs use colon: "connector_ref:gmail"
  const [, colonProvider] = ref.split(":")
  if (colonProvider) return colonProvider
  // Custom connectors use dots: "connector.gstn.verify_gstin"
  const parts = ref.split(".")
  if (parts.length >= 2 && parts[0] === "connector") return parts[1]
  return ref
}

export type CatalogAction = {
  /** The identity a step is authored with — `category.provider.action`. Distinct
   *  from `ref` (the browsing path) and NOT derivable from it. */
  capabilityRef: string
  label: string
  description: string
  provider: string
  requiresConnection: boolean
  category: string
}

/**
 * Actions a step can be built from, for the canvas palette.
 *
 * Server-side search, because the catalogue is ~7,700 enabled actions and a
 * palette shows a dozen. Rows without a `capability_ref` are dropped rather than
 * shown: they are browsing nodes (a provider folder), and adding one would author
 * a step the validator cannot resolve.
 */
export async function searchCatalogActions(
  search: string,
  { limit = 20, category }: { limit?: number; category?: string } = {},
): Promise<CatalogAction[]> {
  const page = await apiGet<CapabilityPage>("/api/v1/capabilities", {
    params: {
      kind: "action",
      limit,
      search: search.trim() || undefined,
      // First segment of `capability_ref` — the section a picker groups by
      // (connector / agent / logic / transform / human / browser).
      category,
    },
  })
  return page.items
    .filter((item) => Boolean(item.capability_ref))
    .map((item) => ({
      capabilityRef: item.capability_ref,
      label: item.label,
      description: item.description,
      provider: connectorFromRef(item.ref),
      requiresConnection: item.requires_connection,
      category: item.display_category ?? "Other",
    }))
}

/**
 * The events a workflow can be STARTED by.
 *
 * The catalogue has always held them — 1,483 rows whose `type` column says
 * "trigger" — but the picker projected every leaf as `kind: "action"`, so a
 * trigger was indistinguishable from a step and the step palette offered both.
 * Now that `kind` tells them apart, this asks for the half that starts a run and
 * `searchCatalogActions` gets the half that a step invokes.
 */
export async function searchCatalogTriggers(
  search: string,
  { limit = 20, category }: { limit?: number; category?: string } = {},
): Promise<CatalogAction[]> {
  const page = await apiGet<CapabilityPage>("/api/v1/capabilities", {
    params: { kind: "trigger", limit, search: search.trim() || undefined, category },
  })
  return page.items
    .filter((item) => Boolean(item.capability_ref))
    .map((item) => ({
      capabilityRef: item.capability_ref,
      label: item.label,
      description: item.description,
      provider: connectorFromRef(item.ref),
      requiresConnection: item.requires_connection,
      category: item.display_category ?? "Other",
    }))
}

/** One field of a step's configuration form, from the capability's input schema. */
export type CapabilityField = {
  name: string
  label: string
  /** What the value has to be. `update_step_input` sends the document's own
   *  format, so a number field must not send the string the user typed. */
  type: "string" | "number" | "integer" | "boolean" | "array" | "object"
  /**
   * Whether the schema actually SAID so, rather than this being our fallback.
   *
   * It matters on the output side: the validator refuses a reference whose type
   * disagrees with the target field (a number into a text field is
   * `type_mismatch`), but accepts one it cannot type at all — and plenty of
   * catalogue outputs declare no type. Collapsing "untyped" into "string" would
   * make the connect picker hide half the outputs that in fact work.
   */
  declared: boolean
  required: boolean
  description: string | null
  /** A closed set of choices, when the schema declares one. */
  options: string[]
}

export type CapabilityDetail = {
  capabilityRef: string
  label: string
  /** The provider's name ("Slack"), not the action's. */
  displayName: string
  description: string
  provider: string
  isTrigger: boolean
  /** Every field the capability accepts, required ones first. */
  fields: CapabilityField[]
  /** Every field it PRODUCES. The other half of wiring: a connection drawn from
   *  this step's output port has to name one of these, and its type decides which
   *  fields downstream can accept it. */
  outputs: CapabilityField[]
  /** Whether the account still has to connect the provider. */
  needsConnection: boolean
}

type RawCapabilityDetail = {
  capability_ref: string
  label: string
  display_name: string
  description: string
  provider: string
  kind: string
  input_schema?: {
    properties?: Record<string, Record<string, unknown>>
    required?: string[]
  }
  output_schema?: {
    properties?: Record<string, Record<string, unknown>>
    required?: string[]
  }
  connection?: { status?: string; required?: boolean }
}

/**
 * One capability in full — the schema a step's form is drawn from.
 *
 * The list endpoint's `params` carries name/label/type/required only; this
 * carries the real JSON Schema, which is where per-field descriptions and enum
 * choices live. The canvas asks per capability_ref and caches: a document has a
 * handful of distinct refs, and the alternative (a form built from the keys the
 * step happens to hold) shows nothing at all for a step just added, which is
 * exactly the case that matters.
 */
export async function getCapability(capabilityRef: string): Promise<CapabilityDetail> {
  const raw = await apiGet<RawCapabilityDetail>(
    `/api/v1/capabilities/${encodeURIComponent(capabilityRef)}`,
  )
  const fields = schemaFields(raw.input_schema)
  const outputs = schemaFields(raw.output_schema)
  return {
    capabilityRef: raw.capability_ref,
    label: raw.label,
    displayName: raw.display_name,
    description: raw.description,
    provider: raw.provider,
    isTrigger: raw.kind === "trigger",
    outputs,
    // Required first, then the schema's own order: a form that opens on the two
    // fields you must fill beats one that opens on nine optional filters.
    fields: [...fields].sort((a, b) => Number(b.required) - Number(a.required)),
    needsConnection: raw.connection?.status === "needs_connect",
  }
}

/** One JSON Schema's properties as flat fields. Used for both sides — an input
 *  form and an output list ask the same three questions of a schema. */
function schemaFields(schema: RawCapabilityDetail["input_schema"]): CapabilityField[] {
  const properties = schema?.properties ?? {}
  const required = new Set(schema?.required ?? [])
  return Object.entries(properties).map(([name, spec]) => ({
    name,
    label: humanize(name),
    type: fieldType(spec),
    declared: typeof spec.type === "string",
    required: required.has(name),
    description: typeof spec.description === "string" ? spec.description : null,
    options: Array.isArray(spec.enum) ? spec.enum.map(String) : [],
  }))
}

/** A schema `type` we can render. Anything exotic (a union, a $ref) is text. */
function fieldType(spec: Record<string, unknown>): CapabilityField["type"] {
  const declared = typeof spec.type === "string" ? spec.type : null
  switch (declared) {
    case "number":
    case "integer":
    case "boolean":
    case "array":
    case "object":
      return declared
    default:
      return "string"
  }
}

function humanize(name: string): string {
  const words = name.replace(/[_.-]+/g, " ").trim()
  return words.replace(/^\w/, (c) => c.toUpperCase())
}
