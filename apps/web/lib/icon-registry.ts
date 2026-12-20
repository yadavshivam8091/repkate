/**
 * Icon registry — workflow-type classification + visuals in ONE place.
 *
 * Replaces the string-`includes()` chains and the twin WORKFLOW_ICONS/ICON_BG
 * maps (producer in lib/api/runs, consumer in the runs page). Adding a type =
 * one entry here.
 */

import {
  BarChart2,
  FileSpreadsheet,
  FileText,
  HardDrive,
  Hash,
  Landmark,
  Mail,
  MessageCircle,
  Network,
  ReceiptText,
  Wallet,
  type LucideIcon,
} from "lucide-react"

export interface WorkflowTypeMeta {
  icon: LucideIcon
  /** Icon tile classes (bg + text). */
  tile: string
  /** Name substrings that classify a workflow into this type. */
  match: readonly string[]
}

const WORKFLOW_TYPES = {
  tax: { icon: Landmark, tile: "bg-blue-50 text-blue-600", match: ["gst", "tax", "tds"] },
  banking: { icon: FileSpreadsheet, tile: "bg-orange-50 text-orange-600", match: ["bank"] },
  payment: { icon: Wallet, tile: "bg-green-50 text-green-600", match: ["pay", "challan"] },
  audit: { icon: BarChart2, tile: "bg-purple-50 text-purple-600", match: ["audit"] },
  invoice: { icon: ReceiptText, tile: "bg-teal-50 text-teal-600", match: ["invoice"] },
  sync: { icon: FileText, tile: "bg-sky-50 text-sky-600", match: [] },
} as const satisfies Record<string, WorkflowTypeMeta>

export type WorkflowTypeKey = keyof typeof WORKFLOW_TYPES

/** Classify a workflow name → type key ("sync" is the catch-all). */
export function workflowTypeFromName(name: string | null | undefined): WorkflowTypeKey {
  const n = (name ?? "").toLowerCase()
  for (const [key, meta] of Object.entries(WORKFLOW_TYPES)) {
    if (meta.match.some((fragment) => n.includes(fragment))) return key as WorkflowTypeKey
  }
  return "sync"
}

/** Defensive lookup for type keys arriving from view-models. */
export function workflowTypeMeta(key: string): WorkflowTypeMeta {
  return WORKFLOW_TYPES[key as WorkflowTypeKey] ?? WORKFLOW_TYPES.sync
}

// ─── Connectors ───────────────────────────────────────────────────────────────

export interface ConnectorTypeMeta {
  icon: LucideIcon
  /** Icon tile classes (bg + text). */
  tile: string
  /** Id substrings that classify a connector into this type. */
  match: readonly string[]
}

const CONNECTOR_TYPES = {
  mail: { icon: Mail, tile: "bg-rose-500/10 text-rose-600", match: ["mail", "smtp"] },
  slack: { icon: Hash, tile: "bg-purple-500/10 text-purple-600", match: ["slack"] },
  whatsapp: { icon: MessageCircle, tile: "bg-emerald-500/10 text-emerald-600", match: ["whatsapp"] },
  drive: { icon: HardDrive, tile: "bg-sky-500/10 text-sky-600", match: ["drive", "sheet"] },
  network: { icon: Network, tile: "bg-primary/10 text-primary", match: [] },
} as const satisfies Record<string, ConnectorTypeMeta>

export type ConnectorTypeKey = keyof typeof CONNECTOR_TYPES

/** Classify a connector id → visual meta ("network" is the catch-all). */
export function matchConnector(id: string): ConnectorTypeMeta {
  const n = id.toLowerCase()
  for (const meta of Object.values(CONNECTOR_TYPES)) {
    if (meta.match.some((fragment) => n.includes(fragment))) return meta
  }
  return CONNECTOR_TYPES.network
}
