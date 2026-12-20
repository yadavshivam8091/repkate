"use client"

import { useEffect, type ComponentType } from "react"

import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { Tabs as UiTabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { cn } from "@/lib/utils"
import { ActionForm } from "@/workflow-app/registry/action-form"
import { RowTable } from "@/workflow-app/registry/row-table"
import { StageTiles } from "@/workflow-app/registry/stage-tiles"
import { StatTile } from "@/workflow-app/registry/stat-tiles"
import { TrendCard } from "@/workflow-app/registry/trend"
import { Board as BoardView, CardGrid, Timeline as TimelineView } from "@/workflow-app/registry/views"
import type { AppRecord } from "@/workflow-app/server/api"
import { useRecords } from "@/workflow-app/sources"
import type { Element } from "@/workflow-app/spec/grammar"
import { useSelection, useSetSelection, useSetState, useStateSnapshot, useStateValue } from "@/workflow-app/state"
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { ActionButton, ActionButtons, useAppAction } from "./actions"
import { columnOf, emptyFor, sectionFor } from "./context"
import { Node, useRender } from "./walk"

/** Block type → the component that draws it. Detail-only blocks are absent on purpose. */
type Of<T extends Element["type"]> = Extract<Element, { type: T }>
type BlockProps<T extends Element["type"]> = { id: string; element: Of<T> }

function Empty({ label }: { label: string }) {
  return (
    <p className="rounded-xl border border-dashed border-outline-variant px-4 py-6 text-center text-sm text-muted-foreground">
      {label}
    </p>
  )
}

function ChartCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Card className="border-outline-variant pt-0">
      <CardHeader className="border-b border-outline-variant/70 bg-surface-container/50 pt-(--card-spacing)">
        <span className="ui-panel-title">{title}</span>
      </CardHeader>
      <CardContent>{children}</CardContent>
    </Card>
  )
}

// ── Containers ──────────────────────────────────────────────────────────────

function Page({ element }: BlockProps<"Page">) {
  return (
    <div className="flex flex-col gap-4">
      {element.children.map((id) => <Node key={id} id={id} />)}
    </div>
  )
}

const ROW_COLS = { 2: "sm:grid-cols-2", 3: "sm:grid-cols-3", 4: "sm:grid-cols-2 lg:grid-cols-4" } as const

/** Equal shares; stacks below the `sm` breakpoint. */
function Row({ element }: BlockProps<"Row">) {
  const n = Math.min(Math.max(element.children.length, 2), 4) as 2 | 3 | 4
  return (
    <div className={cn("grid gap-3", ROW_COLS[n])}>
      {element.children.map((id) => <Node key={id} id={id} />)}
    </div>
  )
}

function Grid({ element }: BlockProps<"Grid">) {
  return (
    <div className={cn("grid gap-3", element.props.columns === 3 ? "sm:grid-cols-2 lg:grid-cols-3" : "sm:grid-cols-2")}>
      {element.children.map((id) => <Node key={id} id={id} />)}
    </div>
  )
}

/** One child per tab; the chosen value is written to the tab's state path. */
function Tabs({ element }: BlockProps<"Tabs">) {
  const { tabs, state } = element.props
  const current = useStateValue(state)
  const set = useSetState()
  useEffect(() => {
    if (current === undefined) set(state, tabs[0].value)
  }, [current, set, state, tabs])
  const value = String(current ?? tabs[0].value)
  return (
    <UiTabs value={value} onValueChange={(v) => set(state, tabs.find((t) => String(t.value) === v)?.value ?? v)}>
      <TabsList>
        {tabs.map((tab) => (
          <TabsTrigger key={String(tab.value)} value={String(tab.value)}>
            {tab.label}
          </TabsTrigger>
        ))}
      </TabsList>
      {tabs.map((tab, i) => (
        <TabsContent key={String(tab.value)} value={String(tab.value)}>
          <Node id={element.children[i]} />
        </TabsContent>
      ))}
    </UiTabs>
  )
}

// ── Figures ─────────────────────────────────────────────────────────────────

function Text({ element }: BlockProps<"Text">) {
  const { sources } = useRender()
  const text = element.props.text ?? sources[element.props.source ?? ""]?.text
  if (!text) return null
  return (
    <div className="rounded-xl border border-outline-variant bg-surface-container-lowest px-4 py-3">
      <p className="whitespace-pre-line text-[13px] leading-relaxed text-on-surface">{text}</p>
    </div>
  )
}

function Stat({ element }: BlockProps<"Stat">) {
  const { sources } = useRender()
  const value = sources[element.props.source]?.value
  return <StatTile label={element.props.label} value={typeof value === "number" ? value : null} tone={element.props.tone} />
}

/** Server-counted per stage on the dashboard payload; the source only says which section. */
function Stages({ element }: BlockProps<"Stages">) {
  const { ctx, iface } = useRender()
  const section = sectionFor(ctx, iface.sources[element.props.source])
  if (!section?.stageTiles.length) return null
  return <StageTiles tiles={section.stageTiles} />
}

function Trend({ element }: BlockProps<"Trend">) {
  const { sources, ctx } = useRender()
  const series = sources[element.props.source]?.series ?? []
  if (series.length < 2) {
    return (
      <ChartCard title={element.props.label}>
        <Empty label={emptyFor(ctx.section?.entity ?? "record")} />
      </ChartCard>
    )
  }
  // ponytail: `split` series collapse into one line until the chart grows a legend.
  const points = series.map((p) => ({ day: p.bucket, runs: p.value, failed: 0 }))
  return <TrendCard points={points} title={element.props.label} unit={(ctx.section?.entity ?? "record").toLowerCase()} />
}

/** Counts per group as bars. ponytail: `as: donut` draws the same bars for now. */
function Breakdown({ element }: BlockProps<"Breakdown">) {
  const { sources, ctx } = useRender()
  const groups = sources[element.props.source]?.groups ?? []
  const max = Math.max(...groups.map((g) => g.value), 1)
  return (
    <ChartCard title={element.props.label}>
      {groups.length === 0 ? (
        <Empty label={emptyFor(ctx.section?.entity ?? "record")} />
      ) : (
        <ol className="flex flex-col gap-2">
          {groups.map((group) => (
            <li key={group.key} className="grid grid-cols-[minmax(0,8rem)_1fr_auto] items-center gap-3 text-[13px]">
              <span className="truncate text-muted-foreground">{group.label}</span>
              <span className="h-2 overflow-hidden rounded-full bg-primary/15">
                <span className="block h-2 rounded-full bg-primary" style={{ width: `${(group.value / max) * 100}%` }} />
              </span>
              <span className="tabular-nums">{group.value}</span>
            </li>
          ))}
        </ol>
      )}
    </ChartCard>
  )
}

// ── Rows ────────────────────────────────────────────────────────────────────

/** A `records` source, paged. Until the endpoint answers, the page's own
 *  unfiltered source falls back to the rows the dashboard embedded. */
function useRows(sourceName: string) {
  const { ctx, iface } = useRender()
  const state = useStateSnapshot()
  const source = iface.sources[sourceName]
  const section = sectionFor(ctx, source)
  const query = useRecords(ctx.appId, section?.id ?? null, sourceName, state)
  const fetched = query.data?.pages.flatMap((page) => page.rows)
  const own = section !== null && section === ctx.section && source?.kind === "records" && source.where.length === 0
  return {
    section,
    rows: fetched ?? (own ? section.rows : []),
    hasMore: !!query.hasNextPage,
    loadMore: () => void query.fetchNextPage(),
  }
}

function rowActionsOf(items: Of<"Table">["props"]["actions"]) {
  return items.length ? (row: AppRecord) => <ActionButtons items={items} item={row} variant="outline" /> : undefined
}

function Table({ id, element }: BlockProps<"Table">) {
  const { ctx, openRecord } = useRender()
  const { section, rows, hasMore, loadMore } = useRows(element.props.source)
  const selected = useSelection(id)
  const setSelected = useSetSelection(id)
  if (!section) return <Empty label="Nothing here yet" />
  return (
    <RowTable
      appId={ctx.appId}
      sectionId={section.id}
      columns={element.props.columns.map((name) => columnOf(section, name))}
      rows={rows}
      emptyLabel={emptyFor(section.entity)}
      skeleton={ctx.skeleton}
      total={rows.length}
      nextCursor={hasMore ? "more" : null}
      onLoadMore={loadMore}
      onOpenRow={(ref) => openRecord(ref, section.id)}
      rowActions={rowActionsOf(element.props.actions)}
      selected={element.props.select ? selected : undefined}
      onSelect={element.props.select ? setSelected : undefined}
    />
  )
}

/** Moves one record to another stage. A picker, not a drag: the board has no
 *  drag support to hang it on yet. */
function StagePicker({ row, lanes }: { row: AppRecord; lanes: string[] }) {
  const { run, pending } = useAppAction()
  const current = row.stage_label ?? row.stage ?? ""
  return (
    <Select
      value={lanes.includes(current) ? current : ""}
      disabled={pending}
      onValueChange={(stage) => void run({ action: "move_stage", params: { stage }, ask: [] }, row)}
    >
      <SelectTrigger size="sm" className="w-full text-xs">
        <SelectValue placeholder={pending ? "Moving…" : "Move to…"} />
      </SelectTrigger>
      <SelectContent>
        {lanes.map((lane) => (
          <SelectItem key={lane} value={lane}>
            {lane}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}

function Board({ element }: BlockProps<"Board">) {
  const { ctx, openRecord } = useRender()
  const { section, rows } = useRows(element.props.source)
  if (!section) return <Empty label="Nothing here yet" />
  const { group } = element.props
  const byField = group !== "stage"
  const lanes = byField ? [...new Set(rows.map((row) => String(row.fields[group] ?? "—")))] : section.lanes
  const movable = !byField && columnOf(section, "stage").set_by === "person"
  const actions = element.props.actions
  const cardActions =
    movable || actions.length
      ? (row: AppRecord) => (
          <>
            {movable ? <StagePicker row={row} lanes={lanes} /> : null}
            {actions.length ? <ActionButtons items={actions} item={row} variant="outline" /> : null}
          </>
        )
      : undefined
  return (
    <BoardView
      appId={ctx.appId}
      sectionId={section.id}
      lanes={lanes}
      laneOf={byField ? (row) => String(row.fields[group] ?? "—") : undefined}
      rows={rows}
      fields={element.props.card.map((name) => columnOf(section, name))}
      emptyLabel={emptyFor(section.entity)}
      skeleton={ctx.skeleton}
      onOpen={(ref) => openRecord(ref, section.id)}
      rowActions={cardActions}
    />
  )
}

function Cards({ element }: BlockProps<"Cards">) {
  const { ctx, openRecord } = useRender()
  const { section, rows } = useRows(element.props.source)
  if (!section) return <Empty label="Nothing here yet" />
  return (
    <CardGrid
      appId={ctx.appId}
      sectionId={section.id}
      rows={rows}
      fields={element.props.fields.map((name) => columnOf(section, name))}
      emptyLabel={emptyFor(section.entity)}
      skeleton={ctx.skeleton}
      onOpen={(ref) => openRecord(ref, section.id)}
      rowActions={rowActionsOf(element.props.actions)}
    />
  )
}

function Timeline({ element }: BlockProps<"Timeline">) {
  const { ctx, openRecord } = useRender()
  const { section, rows } = useRows(element.props.source)
  if (!section) return <Empty label="Nothing here yet" />
  return (
    <TimelineView
      appId={ctx.appId}
      sectionId={section.id}
      rows={rows}
      fields={element.props.fields.map((name) => columnOf(section, name))}
      emptyLabel={emptyFor(section.entity)}
      skeleton={ctx.skeleton}
      onOpen={(ref) => openRecord(ref, section.id)}
    />
  )
}

/** Rows waiting on a person, with their actions inline. */
function Queue({ element }: BlockProps<"Queue">) {
  const { ctx, openRecord } = useRender()
  const { section, rows, hasMore, loadMore } = useRows(element.props.source)
  if (!section) return <Empty label="Nothing here yet" />
  return (
    <RowTable
      appId={ctx.appId}
      sectionId={section.id}
      columns={["subject", "stage", "updated"].map((name) => columnOf(section, name))}
      rows={rows}
      emptyLabel="Nothing needs you right now"
      skeleton={ctx.skeleton}
      total={rows.length}
      nextCursor={hasMore ? "more" : null}
      onLoadMore={loadMore}
      onOpenRow={(ref) => openRecord(ref, section.id)}
      rowActions={rowActionsOf(element.props.actions)}
    />
  )
}

// ── Doing ───────────────────────────────────────────────────────────────────

/** `run_part` submits through the section's own run; `add` and the rest go to
 *  the actions endpoint with what the form collected. */
function Form({ element }: BlockProps<"Form">) {
  const { ctx } = useRender()
  const { run } = useAppAction()
  const section = ctx.section
  const submit = element.on.submit
  if (!section) return null
  const posted = submit && submit.action !== "run_part" ? submit : null
  return (
    <div className="rounded-xl border border-outline-variant bg-surface-container-lowest p-4">
      <ActionForm
        appId={ctx.appId}
        sectionId={section.id}
        slug={ctx.slug}
        label={element.props.label}
        fields={element.props.fields.map((name) => ({ name, label: columnOf(section, name).label }))}
        mode="inline"
        disabled={!ctx.canRun}
        onSubmit={
          posted
            ? async (values) => {
                const result = await run(posted, undefined, values, { quiet: true })
                return { ok: !!result?.ok, error: result?.message }
              }
            : undefined
        }
      />
    </div>
  )
}

function Button({ element }: BlockProps<"Button">) {
  const press = element.on.press
  if (!press) return null
  return (
    <div className="flex justify-end">
      <ActionButton label={element.props.label} binding={press} size="default" />
    </div>
  )
}

export const BLOCKS: Partial<Record<Element["type"], ComponentType<{ id: string; element: never }>>> = {
  Page, Row, Grid, Tabs, Text, Stat, Stages, Trend, Breakdown, Table, Board, Cards, Timeline, Queue, Form, Button,
}
