"use client"

import { useRouter } from "next/navigation"
import { useRef, useState } from "react"
import { useQueryClient, type QueryClient } from "@tanstack/react-query"
import { toast } from "sonner"

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { runAppAction, type AppActionResult } from "@/lib/api/apps"
import { ApiError } from "@/lib/api/client"
import type { AppRecord } from "@/workflow-app/server/api"
import type { ActionItem, Binding, Value } from "@/workflow-app/spec/grammar"
import { useSelected, useSetState, useStateSnapshot } from "@/workflow-app/state"
import { plural } from "@/workflow-app/registry/overview"
import { Gate, useRender } from "./walk"

/** A row field by name; `key` is the row's handle, natives read off the record. */
export function itemField(item: AppRecord, name: string): unknown {
  switch (name) {
    case "key":
      return item.ref
    case "subject":
      return item.title ?? item.subject
    case "stage":
      return item.stage_label ?? item.stage
    case "state":
      return item.state
    case "updated":
      return item.updated_at
    default:
      return item.fields[name]
  }
}

/** A literal, a row field, a state path or the picked rows, resolved. */
export function resolveValue(
  value: Value | { $selection: true } | null | undefined,
  item: AppRecord | undefined,
  state: Record<string, unknown>,
  selected: string[] = [],
): unknown {
  if (value === null || value === undefined || typeof value !== "object") return value
  if ("$item" in value) return item ? itemField(item, value.$item) : undefined
  if ("$state" in value) return state[value.$state]
  return selected
}

/** `${field}` in a confirm title or an ask label reads the row. */
function template(text: string, item: AppRecord | undefined): string {
  return text.replace(/\$\{(\w+)\}/g, (_, key: string) => {
    const value = item ? itemField(item, key) : undefined
    return value === null || value === undefined ? "" : String(value)
  })
}

/** Every `$item` / `$state` / `$selection` inside a params object, resolved. */
function resolveDeep(
  value: unknown,
  item: AppRecord | undefined,
  state: Record<string, unknown>,
  selected: string[] = [],
): unknown {
  if (Array.isArray(value)) return value.map((entry) => resolveDeep(entry, item, state, selected))
  if (value && typeof value === "object") {
    const ref = value as Record<string, unknown>
    if ("$item" in ref || "$state" in ref || "$selection" in ref) {
      return resolveValue(value as Value | { $selection: true }, item, state, selected)
    }
    const out: Record<string, unknown> = {}
    for (const [key, entry] of Object.entries(ref)) out[key] = resolveDeep(entry, item, state, selected)
    return out
  }
  return value
}

/** A binding that acts on the picked rows rather than one record. */
export function actsOnMany(binding: Binding): boolean {
  return !!(binding.params as { records?: unknown }).records
}

type Params = Record<string, unknown>

/** One thing the ask dialog collects. */
type AskField = Binding["ask"][number]

/** What the dialog collected goes into the slot its action fills. */
function withAnswers(action: Binding["action"], params: Params, answers: Params): Params {
  if (Object.keys(answers).length === 0) return params
  const first = Object.values(answers)[0]
  switch (action) {
    case "run_part":
      return { ...params, inputs: { ...(params.inputs as Params), ...answers } }
    case "add":
      return { ...params, values: { ...(params.values as Params), ...answers } }
    case "edit":
      return { ...params, value: answers[String(params.field)] ?? first }
    case "move_stage":
      return { ...params, stage: answers.stage ?? first }
    default:
      return params
  }
}

/** Drops what nothing could fill in, so the rest still travels. */
function filled(values: unknown): Params {
  return Object.fromEntries(
    Object.entries((values ?? {}) as Params).filter(([, value]) => value !== undefined),
  )
}

function blanks(values: unknown): string[] {
  return Object.entries((values ?? {}) as Params)
    .filter(([, value]) => value === undefined || value === null || value === "")
    .map(([name]) => name)
}

/** Names this action still has nothing for. Sending a half-built action would
 *  only be refused by the server, slower and with a worse message. */
function missingIn(action: Binding["action"], params: Params): string[] {
  switch (action) {
    case "run_part":
      return blanks(params.inputs)
    case "add":
      return blanks(params.values)
    // A blank value clears the field on purpose; only "nothing at all" is missing.
    case "edit":
      return params.value === undefined ? [String(params.field)] : []
    case "move_stage":
      return params.stage === undefined || params.stage === null ? ["stage"] : []
    default:
      return []
  }
}

function humanize(name: string): string {
  return name.replace(/[_-]+/g, " ").trim().toLowerCase()
}

/** What to say when the call itself could not be made. */
function trouble(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401 || error.status === 403) {
      return "You're not allowed to do this. Ask whoever set this app up."
    }
    if (error.status === 404) return "This button isn't ready yet. Nothing was changed."
  }
  return "We couldn't reach this app just now. Nothing was changed — try again."
}

/** Rows, figures and record history all go stale the moment something changes. */
async function refetch(client: QueryClient, appId: string) {
  await Promise.all([
    client.invalidateQueries({ queryKey: ["app-records", appId] }),
    client.invalidateQueries({ queryKey: ["app-sources", appId] }),
    client.invalidateQueries({ queryKey: ["app-history", appId] }),
  ])
}

/** Actions that always ask first — they reach the outside world. */
const CONFIRMS = new Set<Binding["action"]>(["run_part"])

/**
 * Runs one binding. `view`, `open` and `ask` stay in the browser; everything
 * else resolves its params and posts the one actions endpoint.
 */
export function useAppAction() {
  const { ctx, openRecord } = useRender()
  const state = useStateSnapshot()
  const selected = useSelected()
  const setState = useSetState()
  const router = useRouter()
  const client = useQueryClient()
  const [pending, setPending] = useState(false)
  const key = useRef<string | null>(null)

  const run = async (
    binding: Binding,
    item?: AppRecord,
    answers: Params = {},
    /** `quiet`: the caller shows the message itself (a form does). */
    opts: { quiet?: boolean } = {},
  ): Promise<AppActionResult | null> => {
    const say = (ok: boolean, message: string) => {
      if (!opts.quiet) (ok ? toast.success : toast.error)(message)
      return { ok, message, run_id: null, record: null }
    }
    if (binding.action === "view") {
      setState(binding.params.state, resolveValue(binding.params.value, item, state))
      return null
    }
    if (binding.action === "open") {
      if (binding.params.record && item) {
        openRecord(item.ref, ctx.section?.id ?? null)
        return null
      }
      if (binding.params.section) {
        const named = binding.params.section
        const target = ctx.sections.find((s) => s.id === named || s.name === named)
        if (target) router.push(`/workflowapp/${ctx.slug}/sections/${target.id}`)
        else toast.error("That part of this app isn't here any more.")
        return null
      }
      if (binding.params.url && item) {
        const url = itemField(item, binding.params.url)
        if (typeof url === "string" && url) window.open(url, "_blank", "noopener,noreferrer")
        else toast.error(`This record has no ${humanize(binding.params.url)} to open.`)
      }
      return null
    }
    if (binding.action === "ask") {
      toast("Asking about a record isn't available in this app yet.")
      return null
    }

    const many = actsOnMany(binding)
    if (many && selected.length === 0) return say(false, "Pick a few rows first, then press this again.")
    const params = withAnswers(
      binding.action,
      resolveDeep(binding.params, item, state, selected) as Params,
      answers,
    )
    if (many) delete params.records
    // Row values a page button cannot know are filled in per row by the server.
    if (many && binding.action === "run_part") params.inputs = filled(params.inputs)
    const missing = many && binding.action === "run_part" ? [] : missingIn(binding.action, params)
    if (missing.length > 0) {
      const names = missing.map(humanize).join(" and ")
      return say(false, `Nothing was sent — ${names} ${missing.length > 1 ? "are" : "is"} empty. Fill that in and try again.`)
    }

    key.current ??= crypto.randomUUID()
    setPending(true)
    try {
      const result = await runAppAction(ctx.appId, {
        section_id: ctx.section?.id ?? null,
        action: binding.action,
        params,
        record: item?.ref ?? null,
        records: many ? selected : null,
        idempotency_key: key.current,
      })
      if (result.ok) {
        key.current = null
        if (!opts.quiet) toast.success(result.message || "Done.")
        await refetch(client, ctx.appId)
        router.refresh()
      } else if (!opts.quiet) {
        toast.error(result.message || "That didn't go through. Nothing was changed.")
      }
      return result
    } catch (error) {
      return say(false, trouble(error))
    } finally {
      setPending(false)
    }
  }

  return { run, pending }
}

/** The small dialog that collects what a binding asks for before it is sent. */
function AskDialog({
  title,
  label,
  fields,
  item,
  open,
  onOpenChange,
  onSubmit,
  pending,
}: {
  title: string
  label: string
  fields: AskField[]
  item?: AppRecord
  open: boolean
  onOpenChange: (open: boolean) => void
  onSubmit: (values: Params) => void
  pending: boolean
}) {
  const [values, setValues] = useState<Record<string, string>>({})
  const set = (name: string, value: string) => setValues((current) => ({ ...current, [name]: value }))
  const incomplete = fields.some((field) => field.required && !(values[field.name] ?? "").trim())
  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) setValues({})
        onOpenChange(next)
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <form
          className="flex flex-col gap-3"
          onSubmit={(event) => {
            event.preventDefault()
            if (!incomplete && !pending) onSubmit(values)
          }}
        >
          {fields.map((field) => (
            <div key={field.name} className="flex flex-col gap-1.5">
              <Label htmlFor={`ask-${field.name}`} className="text-xs">
                {template(field.label, item)}
              </Label>
              {field.kind === "choice" && field.options.length > 0 ? (
                <Select value={values[field.name] ?? ""} onValueChange={(value) => set(field.name, value)}>
                  <SelectTrigger id={`ask-${field.name}`} className="w-full">
                    <SelectValue placeholder="Choose one" />
                  </SelectTrigger>
                  <SelectContent>
                    {field.options.map((option) => (
                      <SelectItem key={option} value={option}>
                        {option}
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              ) : (
                <Input
                  id={`ask-${field.name}`}
                  type={field.kind === "number" ? "number" : field.kind === "date" ? "date" : "text"}
                  value={values[field.name] ?? ""}
                  disabled={pending}
                  onChange={(event) => set(field.name, event.target.value)}
                />
              )}
            </div>
          ))}
          <DialogFooter>
            <Button type="submit" size="sm" disabled={incomplete || pending}>
              {pending ? "Working…" : label}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

const PICK_FIRST = "Pick a few rows first."

/** "3 leads" — the app's own word for a record, in the plain plural. */
function things(entity: string | undefined, count: number): string {
  const word = entity || "record"
  return (count === 1 ? word : plural(word)).toLowerCase()
}

type Look = { size?: "sm" | "default"; variant?: "default" | "outline" | "ghost" }

/** A labelled action: confirms when it should, asks for what it needs, then runs. */
export function ActionButton({
  label: given,
  binding,
  item,
  size = "sm",
  variant = "default",
}: { label: string; binding: Binding; item?: AppRecord } & Look) {
  const { run, pending } = useAppAction()
  const { ctx } = useRender()
  const selected = useSelected()
  const [confirming, setConfirming] = useState(false)
  const [asking, setAsking] = useState(false)
  const many = actsOnMany(binding)
  const count = many ? selected.length : 0
  const label = count > 0 ? `${given} (${count})` : given
  // A press on many always asks first, and what it asks names how many.
  const confirm = many
    ? { title: `${given} — ${count} ${things(ctx.section?.entity, count)}?`, body: null }
    : binding.confirm ?? (CONFIRMS.has(binding.action) ? { title: `Go ahead with ${label}?`, body: null } : null)
  const fields = binding.ask ?? []

  const proceed = () => {
    if (fields.length > 0) setAsking(true)
    else void run(binding, item)
  }

  return (
    <>
      <Button
        type="button"
        size={size}
        variant={variant}
        disabled={pending || (many && count === 0)}
        title={many && count === 0 ? PICK_FIRST : undefined}
        onClick={() => (confirm ? setConfirming(true) : proceed())}
      >
        {pending ? "Working…" : label}
      </Button>
      {many && count === 0 ? (
        <span className="self-center text-xs text-muted-foreground">{PICK_FIRST}</span>
      ) : null}
      {confirm ? (
        <AlertDialog open={confirming} onOpenChange={setConfirming}>
          <AlertDialogContent>
            <AlertDialogHeader>
              <AlertDialogTitle>{template(confirm.title, item)}</AlertDialogTitle>
              {confirm.body ? (
                <AlertDialogDescription>{template(confirm.body, item)}</AlertDialogDescription>
              ) : null}
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel>Cancel</AlertDialogCancel>
              <AlertDialogAction
                onClick={() => {
                  setConfirming(false)
                  proceed()
                }}
              >
                {label}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      ) : null}
      {fields.length > 0 ? (
        <AskDialog
          title={confirm ? template(confirm.title, item) : label}
          label={label}
          fields={fields}
          item={item}
          open={asking}
          pending={pending}
          onOpenChange={setAsking}
          onSubmit={(values) => {
            setAsking(false)
            void run(binding, item, values)
          }}
        />
      ) : null}
    </>
  )
}

/** Row actions for one record, each behind its own visibility. */
export function ActionButtons({ items, item, ...look }: { items: ActionItem[]; item?: AppRecord } & Look) {
  return (
    <>
      {items.map((action) => (
        <Gate key={action.label} visible={action.visible ?? action.press.visible}>
          <ActionButton label={action.label} binding={action.press} item={item} {...look} />
        </Gate>
      ))}
    </>
  )
}
