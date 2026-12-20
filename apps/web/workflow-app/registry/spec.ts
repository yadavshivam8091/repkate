/**
 * The `app.v1` subset the renderer reads — mirrors the backend contracts.
 *
 * The spec is resolved and consumed server-side; nothing here may be handed to
 * a client island. Fields the registry does not render yet (controls, board
 * variant, row actions, `data`, `extensions`) are deliberately absent: an
 * unknown key is ignored, which is the escape hatch the registry is built on.
 */

import type { Aggregate } from "./stat-tiles"
import type { Detail, Layout, Source } from "@/workflow-app/spec/grammar"

export type Tone = "plain" | "warn" | "good"

export type Tile = { label: string; value: Aggregate; tone: Tone }

/** `subject`/`stage`/`updated`/`state` are AppRecord natives; the semantic
 * kinds tag what a `fields[name]` value IS. The renderer owns what each one
 * looks like — money is always tabular, right-aligned and Indian-grouped
 * because THIS file's components say so, never because a spec asked. */
export type ColumnKind =
  | "subject"
  | "stage"
  | "updated"
  | "state"
  | "field"
  | "currency"
  | "quantity"
  | "timestamp"
  | "person"
  | "phone"
  | "email"
  | "reference"
  | "text"
  | "badge"
  | "link"
  | "table"

/** `set_by: person` marks a value people write (the app may `edit` it). */
export type Column = { name: string; label: string; kind: ColumnKind; set_by?: "person" | "automation" }

/** interface.v2: absent `layout` means today's fixed rendering. */
export type InterfaceFields = {
  sources?: Record<string, Source>
  layout?: Layout | null
  detail?: Detail | null
}

export type FormField = { name: string; label: string }

export type ActionSpec = { id: string; label: string; fields: FormField[] }

export type TableView = {
  variant: "table"
  columns: Column[]
  empty_label: string
}

/** Cards in lanes; `lanes` are stage labels in order. */
export type BoardView = {
  variant: "board"
  lane_field: string
  lanes: string[]
  card_fields: Column[]
  empty_label: string
}

/** The author's hint for how a section's rows are laid out. */
export type RowsView = "table" | "board" | "timeline" | "cards"

/** Rows as messages — who said what, when. Roles name AppRecord fields. */
export type FeedView = {
  variant: "feed"
  body: string
  who?: string | null
  when?: string | null
  tag?: string | null
  empty_label: string
}

/** One computed digest above the rows, read off the NEWEST row's fields. */
export type SummarySpec = { field: string; label: string }

export type TrackerSection = {
  archetype: "tracker"
  entity_label: string
  tiles?: Tile[]
  summary?: SummarySpec | null
  collection: TableView | BoardView | FeedView | { variant: string }
  action?: ActionSpec | null
  view?: RowsView
  /** From a plan: the stages a row moves through, before any part is built. */
  planned?: { stages?: string[]; intake?: string | null } | null
} & InterfaceFields

export type UtilitySection = {
  archetype: "utility"
  entity_label: string
  form: ActionSpec
  history: TableView
} & InterfaceFields

export type SectionSpec = TrackerSection | UtilitySection

/** Unknown collection variants render nothing rather than breaking the page. */
export function isTable(collection: { variant: string }): collection is TableView {
  return collection.variant === "table"
}

export function isFeed(collection: { variant: string }): collection is FeedView {
  return collection.variant === "feed"
}

export function isBoard(collection: { variant: string }): collection is BoardView {
  return collection.variant === "board"
}
