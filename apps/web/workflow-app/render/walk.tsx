"use client"

/**
 * The interface.v2 layout renderer: a thin walker over `layout.elements`.
 *
 * Renderer decision (spike, 2026-09-11): NOT `@json-render/react`.
 * - Its peer is react ^19.2.3; this app runs 19.1.0 — adopting it means a React
 *   bump plus two packages in the lockfile for what fits in this file.
 * - Its `visible` grammar knows $state/$item/$index only; our `$role` would need
 *   a spec rewrite before render.
 * - Its action binding differs from ours (confirm wants `message`, no `ask`, no
 *   per-binding `visible`), so the adapter would be the size of the walker.
 * Its registry components could have called our hooks (a) and its store could
 * have held client state only (b); `$role` (c) was the failing condition.
 * Blocks stay ordinary React components, client state sits in zustand (already
 * installed), records stay in the query cache.
 */

import { createContext, useContext, useMemo, useState, type ReactNode } from "react"

import type { SourceValue } from "@/lib/api/apps"
import { RowDetailSheet } from "@/workflow-app/registry/row-detail-sheet"
import { useSources } from "@/workflow-app/sources"
import { Interface, type Detail as DetailSpec, type Visible } from "@/workflow-app/spec/grammar"
import { LayoutStoreProvider, createLayoutStore, useStateSnapshot, useStateValue } from "@/workflow-app/state"
import { ActionButtons, useAppAction } from "./actions"
import { BLOCKS } from "./blocks"
import type { RenderCtx } from "./context"

type Render = {
  ctx: RenderCtx
  iface: Interface
  sources: Record<string, SourceValue>
  openRecord: (ref: string, sectionId: string | null) => void
}

const RenderContext = createContext<Render | null>(null)

export function useRender(): Render {
  const value = useContext(RenderContext)
  if (!value) throw new Error("LayoutRenderer missing")
  return value
}

/** Draws an interface. Rejects a malformed one with a message, never a crash. */
export function LayoutRenderer({ iface: raw, ctx }: { iface: unknown; ctx: RenderCtx }) {
  // Re-parsed when the interface changes: a screen streamed in grows block by block.
  const parsed = useMemo(() => Interface.safeParse(raw), [raw])
  const [store] = useState(() => createLayoutStore(parsed.success ? parsed.data.layout.state : {}))
  if (!parsed.success) {
    return (
      <p className="rounded-xl border border-dashed border-outline-variant px-4 py-6 text-center text-sm text-muted-foreground">
        This screen could not be drawn.
      </p>
    )
  }
  return (
    <LayoutStoreProvider value={store}>
      <Tree iface={parsed.data} ctx={ctx} />
    </LayoutStoreProvider>
  )
}

function Tree({ iface, ctx }: { iface: Interface; ctx: RenderCtx }) {
  const state = useStateSnapshot()
  // Rows page through their own hook; everything else resolves in one request.
  const names = Object.entries(iface.sources)
    .filter(([, s]) => s.kind !== "records" && s.kind !== "history")
    .map(([name]) => name)
  const sources = useSources(ctx.appId, names, ctx.section?.id ?? null, state)
  const [open, setOpen] = useState<{ ref: string; sectionId: string | null } | null>(null)
  const detail = iface.detail
  return (
    <RenderContext.Provider
      value={{
        ctx,
        iface,
        sources: sources.data?.sources ?? {},
        openRecord: (ref, sectionId) => setOpen({ ref, sectionId }),
      }}
    >
      <Node id={iface.layout.root} />
      <Detail
        open={open}
        onClose={() => setOpen(null)}
        detail={detail ?? null}
      />
    </RenderContext.Provider>
  )
}

/** The expanded record: its fields (the ones people set are editable), its
 *  history, and the actions the spec gives it. */
function Detail({
  open,
  onClose,
  detail,
}: {
  open: { ref: string; sectionId: string | null } | null
  onClose: () => void
  detail: DetailSpec | null
}) {
  const { ctx } = useRender()
  const { run } = useAppAction()
  return (
    <RowDetailSheet
      appId={ctx.appId}
      sectionId={open?.sectionId ?? ctx.section?.id ?? ""}
      rowRef={open?.ref ?? null}
      onOpenChange={(isOpen) => !isOpen && onClose()}
      history={!!detail?.history}
      comments={!!detail?.comments}
      related={!!detail?.related.length}
      entity={ctx.section?.entity ?? "record"}
      columns={ctx.section?.columns ?? []}
      onEdit={async (record, field, value) => {
        const result = await run({ action: "edit", params: { field, value }, ask: [] }, record)
        return { ok: !!result?.ok }
      }}
      actions={
        detail?.actions.length
          ? (record) => <ActionButtons items={detail.actions} item={record} variant="outline" />
          : undefined
      }
    />
  )
}

/** `visible`: a state path holding a value, or the viewer's role. */
function useVisible(visible: Visible | null | undefined, role: string | null): boolean {
  const path = visible && "$state" in visible ? visible.$state : ""
  const current = useStateValue(path)
  if (!visible) return true
  if ("$state" in visible) return String(current) === String(visible.eq)
  return role === null || role === visible.$role
}

/** Renders children only while `visible` holds. */
export function Gate({ visible, children }: { visible: Visible | null | undefined; children: ReactNode }) {
  const { ctx } = useRender()
  return useVisible(visible, ctx.role) ? <>{children}</> : null
}

/** One element by id: its block component, or nothing for an unknown type. */
export function Node({ id }: { id: string }) {
  const { iface, ctx } = useRender()
  const element = iface.layout.elements[id]
  const visible = useVisible(element?.visible, ctx.role)
  if (!element || !visible) return null
  const Block = BLOCKS[element.type]
  return Block ? <Block id={id} element={element as never} /> : null
}
