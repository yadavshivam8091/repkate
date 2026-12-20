"use client"

import { useEffect, useState } from "react"
import { toast } from "sonner"

import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { formatDateTime, relativeTime } from "@/lib/format"
import { getRowDetailAction } from "@/workflow-app/server/actions"
import type { AppRecord, RowDetail, TimelineEntry } from "@/workflow-app/server/api"
import { useAddComment, useComments, useDeleteComment, useHistory, useRelated } from "@/workflow-app/sources"
import type { RelatedGroup } from "@/lib/api/apps"
import type { Column } from "./spec"

const DOT: Record<TimelineEntry["state"], string> = {
  done: "bg-emerald-500",
  failed: "bg-rose-500",
  upcoming: "bg-outline-variant",
}

/**
 * A row, expanded: its fields in full (a 13px table cell truncates nested
 * values; this doesn't) and its milestone timeline — every stage the section
 * declares, marked done / failed / upcoming, never a step name.
 *
 * Fetched on open rather than preloaded: a list of 25 rows must not cost 25
 * detail calls when nobody expands any of them.
 */
export function RowDetailSheet({
  appId,
  sectionId,
  rowRef,
  onOpenChange,
  history = false,
  comments = false,
  related = false,
  entity = "record",
  actions,
  columns = [],
  onEdit,
}: {
  appId: string
  sectionId: string
  rowRef: string | null
  onOpenChange: (open: boolean) => void
  /** Also show every automation touch on this record (interface.v2 `detail.history`). */
  history?: boolean
  /** Also show the team's thread on this record (interface.v2 `detail.comments`). */
  comments?: boolean
  /** Also show what belongs to this record (interface.v2 `detail.related`). */
  related?: boolean
  /** What one record is called, for the thread's empty state ("this lead"). */
  entity?: string
  /** The detail's own actions, drawn under the title. */
  actions?: (record: RowDetail["record"]) => React.ReactNode
  /** What the section's fields are; the ones people set become editable. */
  columns?: Column[]
  /** Save one field people set. A refusal comes back as `ok: false`. */
  onEdit?: (record: AppRecord, field: string, value: string) => Promise<{ ok: boolean }>
}) {
  const [detail, setDetail] = useState<RowDetail | null>(null)
  const [loading, setLoading] = useState(false)
  // Following a link re-points the SAME sheet at the other section's record.
  // Read-only there: no columns to label it with, nothing to edit or press.
  const [followed, setFollowed] = useState<{ sectionId: string; ref: string } | null>(null)
  const openSection = followed?.sectionId ?? sectionId
  const openRef = followed?.ref ?? rowRef
  const events = useHistory(appId, openRef, openSection, history && !followed).data?.events ?? []
  const groups = useRelated(appId, openRef, openSection, related && !followed).data?.groups ?? []

  useEffect(() => setFollowed(null), [appId, sectionId, rowRef])

  useEffect(() => {
    if (!openRef) {
      setDetail(null)
      return
    }
    let cancelled = false
    setLoading(true)
    getRowDetailAction(appId, openSection, openRef).then((result) => {
      if (!cancelled) {
        setDetail(result)
        setLoading(false)
      }
    })
    return () => {
      cancelled = true
    }
  }, [appId, openSection, openRef])

  const record = detail?.record

  /** Shows the new value at once, puts the old one back if it is refused. */
  const save = async (field: string, value: string): Promise<boolean> => {
    if (!detail || !onEdit) return false
    const previous = detail
    setDetail({ ...detail, record: { ...detail.record, fields: { ...detail.record.fields, [field]: value } } })
    const result = await onEdit(previous.record, field, value)
    if (!result.ok) setDetail(previous)
    return result.ok
  }

  return (
    <Sheet open={rowRef !== null} onOpenChange={onOpenChange}>
      <SheetContent className="flex flex-col gap-6 overflow-y-auto">
        <SheetHeader>
          <SheetTitle>{record?.title ?? record?.subject ?? "Loading…"}</SheetTitle>
          {record?.title ? <SheetDescription>{record.subject}</SheetDescription> : null}
        </SheetHeader>

        {loading ? (
          <div className="flex flex-col gap-3 px-4">
            <Skeleton className="h-4 w-3/4" />
            <Skeleton className="h-4 w-1/2" />
            <Skeleton className="h-4 w-2/3" />
          </div>
        ) : detail ? (
          <div className="flex flex-col gap-6 px-4">
            {actions && record && !followed ? (
              <div className="flex flex-wrap gap-2">{actions(record)}</div>
            ) : null}
            {Object.keys(record?.fields ?? {}).length > 0 ? (
              <div className="flex flex-col gap-2">
                {Object.entries(record!.fields).map(([name, value]) => {
                  const column = followed ? undefined : columns.find((c) => c.name === name)
                  const mine = onEdit && !followed && column?.set_by === "person"
                  return (
                    <div key={name} className="flex items-baseline justify-between gap-4 text-sm">
                      <span className="text-muted-foreground">{column?.label ?? name}</span>
                      {mine ? (
                        <EditableValue
                          value={value}
                          onSave={(next) => save(name, next)}
                        />
                      ) : (
                        <span className="text-right">{fieldText(value)}</span>
                      )}
                    </div>
                  )
                })}
              </div>
            ) : null}

            {detail.timeline.length > 0 ? (
              <ol className="flex flex-col gap-3">
                {detail.timeline.map((entry) => (
                  <li key={entry.label} className="flex items-center gap-3 text-sm">
                    <span className={`size-2 shrink-0 rounded-full ${DOT[entry.state]}`} />
                    <span className={entry.state === "upcoming" ? "text-muted-foreground" : ""}>
                      {entry.label}
                    </span>
                    {entry.at ? (
                      <span className="ml-auto shrink-0 text-xs text-muted-foreground">
                        {formatDateTime(entry.at)}
                      </span>
                    ) : null}
                  </li>
                ))}
              </ol>
            ) : null}

            {history && events.length > 0 ? (
              <ol className="flex flex-col gap-2 border-t border-outline-variant pt-4">
                {events.map((event, i) => (
                  <li key={`${event.at}-${i}`} className="flex items-baseline gap-3 text-sm">
                    <span className="text-muted-foreground">{event.at ? formatDateTime(event.at) : "—"}</span>
                    <span>{event.label}</span>
                    {event.part ? <span className="ml-auto text-xs text-muted-foreground">{event.part}</span> : null}
                  </li>
                ))}
              </ol>
            ) : null}
          </div>
        ) : null}

        {/* Outside the record, like comments: what belongs to it lives in
            ANOTHER section's store, and says so in its own words when that
            store cannot be reached — a record we cannot read must not hide it. */}
        {groups.length > 0 ? (
          <div className="flex flex-col gap-6 px-4">
            {groups.map((group) => (
              <RelatedTable
                key={group.section}
                group={group}
                onOpen={(ref) => setFollowed({ sectionId: group.section, ref })}
              />
            ))}
          </div>
        ) : null}

        {/* Outside the record: comments are ours, so the thread reads even when
            the customer's store cannot be reached. */}
        {comments && !followed ? (
          <div className="px-4 pb-4">
            <CommentThread appId={appId} sectionId={sectionId} rowRef={rowRef} entity={entity} />
          </div>
        ) : null}
      </SheetContent>
    </Sheet>
  )
}

/**
 * One other section's rows that belong to this record, headed in that
 * section's own words. Read-only in this phase — a click opens that record,
 * nothing is created or changed across a link.
 */
function RelatedTable({ group, onOpen }: { group: RelatedGroup; onOpen: (ref: string) => void }) {
  return (
    <div className="flex flex-col gap-2 border-t border-outline-variant pt-4">
      <h3 className="text-sm font-medium">{group.name}</h3>
      {group.error ? (
        <p className="text-sm text-muted-foreground">{group.error}</p>
      ) : group.rows.length === 0 ? (
        <p className="text-sm text-muted-foreground">No {group.entity.toLowerCase()}s yet.</p>
      ) : (
        <ul className="flex flex-col">
          {group.rows.map((row) => (
            <li key={row.ref}>
              <button
                type="button"
                className="flex w-full items-baseline justify-between gap-4 rounded px-1 py-1.5 text-left text-sm hover:bg-surface-container"
                onClick={() => onOpen(row.ref)}
              >
                <span className="truncate">{row.title ?? row.subject}</span>
                {row.stage_label ?? row.stage ? (
                  <span className="shrink-0 text-xs text-muted-foreground">
                    {row.stage_label ?? row.stage}
                  </span>
                ) : null}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

/** One value people set: typed in place, saved when you leave it or press Enter. */
function EditableValue({ value, onSave }: { value: unknown; onSave: (value: string) => Promise<boolean> }) {
  const text = value === null || value === undefined ? "" : String(value)
  const [draft, setDraft] = useState(text)
  const [saving, setSaving] = useState(false)
  useEffect(() => setDraft(text), [text])
  const commit = async () => {
    if (draft === text || saving) return
    setSaving(true)
    const ok = await onSave(draft)
    setSaving(false)
    if (!ok) setDraft(text)
  }
  return (
    <Input
      value={draft}
      disabled={saving}
      className="h-8 w-44 text-right"
      onChange={(event) => setDraft(event.target.value)}
      onBlur={() => void commit()}
      onKeyDown={(event) => {
        if (event.key === "Enter") event.currentTarget.blur()
        if (event.key === "Escape") setDraft(text)
      }}
    />
  )
}

function fieldText(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—"
  if (typeof value === "object") return JSON.stringify(value)
  return String(value)
}

/**
 * The team's thread on one record: who said what, when, in plain relative
 * words. Adding shows the note at once and takes it back with the server's own
 * sentence if it is refused.
 */
function CommentThread({
  appId,
  sectionId,
  rowRef,
  entity,
}: {
  appId: string
  sectionId: string
  rowRef: string | null
  entity: string
}) {
  const thread = useComments(appId, rowRef, sectionId)
  const add = useAddComment(appId, rowRef, sectionId)
  const remove = useDeleteComment(appId, rowRef, sectionId)
  const [draft, setDraft] = useState("")
  const notes = thread.data?.comments ?? []

  const send = () => {
    const body = draft.trim()
    if (!body || add.isPending) return
    setDraft("")
    add.mutate(body, { onError: (error) => toast.error(message(error)) })
  }

  return (
    <div className="flex flex-col gap-3 border-t border-outline-variant pt-4">
      {notes.length === 0 && !thread.isLoading ? (
        <p className="text-sm text-muted-foreground">No notes on this {entity.toLowerCase()} yet.</p>
      ) : (
        <ol className="flex flex-col gap-3">
          {notes.map((note) => (
            <li key={note.id} className="group flex flex-col gap-1 text-sm">
              <div className="flex items-baseline gap-2 text-xs text-muted-foreground">
                <span>{note.mine ? "You" : "A teammate"}</span>
                <span>{relativeTime(note.at)}</span>
                {note.mine && !note.id.startsWith("pending-") ? (
                  <button
                    type="button"
                    className="ml-auto opacity-0 transition-opacity group-hover:opacity-100 focus-visible:opacity-100 hover:underline"
                    onClick={() =>
                      remove.mutate(note.id, { onError: (error) => toast.error(message(error)) })
                    }
                  >
                    Delete
                  </button>
                ) : null}
              </div>
              <p className="whitespace-pre-wrap">{note.body}</p>
            </li>
          ))}
        </ol>
      )}
      <div className="flex flex-col items-end gap-2">
        <Textarea
          value={draft}
          rows={2}
          placeholder="Add a note for the team…"
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) send()
          }}
        />
        <Button size="sm" disabled={!draft.trim() || add.isPending} onClick={send}>
          Add note
        </Button>
      </div>
    </div>
  )
}

/** The server's own sentence when there is one. */
function message(error: unknown): string {
  return error instanceof Error && error.message ? error.message : "That note didn't go through."
}
