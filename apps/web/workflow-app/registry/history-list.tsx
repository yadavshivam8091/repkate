import { RowTable } from "./row-table"
import type { AppRecord } from "@/workflow-app/server/api"
import type { Column } from "./spec"

/**
 * Registry component ④: what a utility section has done lately. Same table as
 * the tracker's collection with no per-row affordances — a separate registry
 * name because the dispatcher and the spec speak of them separately, not a
 * second implementation.
 */
export function HistoryList(props: {
  appId: string
  sectionId: string
  columns: Column[]
  rows: AppRecord[]
  emptyLabel: string
  total: number
  nextCursor: string | null
}) {
  return <RowTable {...props} />
}
