import { z } from "zod"

/**
 * Zod mirror of the backend's `interface.v2` grammar (pydantic, the truth).
 * Names match the JSON Schema `$defs` one-to-one; `grammar.check.ts` proves
 * both directions against the golden schema.
 */

const STATE_PATH = /^\/[A-Za-z0-9_][A-Za-z0-9_/-]*$/
const DURATION = /^\d+[hdw]$/

// ── Expressions ─────────────────────────────────────────────────────────────

export const Scalar = z.union([z.string(), z.number(), z.boolean()])
export type Scalar = z.infer<typeof Scalar>

export const ItemRef = z.strictObject({ $item: z.string().min(1) })
export const StateRef = z.strictObject({ $state: z.string().regex(STATE_PATH) })
export const RoleRef = z.strictObject({ $role: z.string().min(1) })
export const SelectionRef = z.strictObject({ $selection: z.literal(true) })
export const StateIs = z.strictObject({ $state: z.string().regex(STATE_PATH), eq: Scalar })

export const Value = z.union([Scalar, ItemRef, StateRef])
export const Visible = z.union([StateIs, RoleRef])
export type Value = z.infer<typeof Value>
export type Visible = z.infer<typeof Visible>

// ── Predicates ──────────────────────────────────────────────────────────────

const Period = z.enum(["today", "this_week", "this_month", "this_quarter"])
const field = z.string().min(1)

export const Eq = z.strictObject({ kind: z.literal("eq"), field, value: z.union([Scalar, StateRef]) })
export const In = z.strictObject({ kind: z.literal("in"), field, values: z.union([z.array(Scalar), StateRef]) })
export const Empty = z.strictObject({ kind: z.literal("empty"), field })
export const NotEmpty = z.strictObject({ kind: z.literal("not_empty"), field })
export const Gt = z.strictObject({ kind: z.literal("gt"), field, value: z.union([Scalar, StateRef]) })
export const Lt = z.strictObject({ kind: z.literal("lt"), field, value: z.union([Scalar, StateRef]) })
export const OlderThan = z.strictObject({ kind: z.literal("older_than"), field, than: z.string().regex(DURATION) })
export const NewerThan = z.strictObject({ kind: z.literal("newer_than"), field, than: z.string().regex(DURATION) })
export const Within = z.strictObject({ kind: z.literal("within"), field, period: z.union([Period, StateRef]) })

export const Predicate = z.discriminatedUnion("kind", [Eq, In, Empty, NotEmpty, Gt, Lt, OlderThan, NewerThan, Within])
export type Predicate = z.infer<typeof Predicate>

// ── Sources ─────────────────────────────────────────────────────────────────

export const Sort = z.strictObject({ field: z.string(), dir: z.enum(["asc", "desc"]).default("desc") })

const source = { section: z.string().nullable().optional(), where: z.array(Predicate).default([]) }

export const Records = z.strictObject({
  ...source,
  kind: z.literal("records"),
  sort: Sort.nullable().optional(),
  page: z.number().int().min(1).max(200).default(50),
})
export const Aggregate = z.strictObject({
  ...source,
  kind: z.literal("aggregate"),
  fn: z.enum(["count", "sum"]).default("count"),
  field: z.string().nullable().optional(),
})
export const Series = z.strictObject({
  ...source,
  kind: z.literal("series"),
  by: z.string(),
  period: z.enum(["day", "week", "month"]).default("week"),
  split_by: z.string().nullable().optional(),
})
export const Groups = z.strictObject({ ...source, kind: z.literal("groups"), by: z.string() })
export const History = z.strictObject({ ...source, kind: z.literal("history"), record: ItemRef.default({ $item: "key" }) })
export const Related = z.strictObject({
  ...source,
  kind: z.literal("related"),
  section: z.string(),
  record: ItemRef.default({ $item: "key" }),
  sort: Sort.nullable().optional(),
  page: z.number().int().min(1).max(200).default(50),
})
export const Latest = z.strictObject({ ...source, kind: z.literal("latest"), of: z.string(), field: z.string() })

export const Source = z.discriminatedUnion("kind", [Records, Aggregate, Series, Groups, History, Related, Latest])
export type Source = z.infer<typeof Source>

// ── Actions ─────────────────────────────────────────────────────────────────

export const Confirm = z.strictObject({ title: z.string().min(1), body: z.string().nullable().optional() })
export const AskField = z.strictObject({
  name: z.string().min(1),
  label: z.string().min(1),
  kind: z.enum(["text", "number", "date", "choice", "person"]).default("text"),
  options: z.array(z.string()).default([]),
  required: z.boolean().default(true),
})

const binding = { confirm: Confirm.nullable().optional(), ask: z.array(AskField).default([]), visible: Visible.nullable().optional() }

export const RunPartParams = z.strictObject({
  part: z.string().min(1),
  records: SelectionRef.nullable().optional(),
  inputs: z.record(z.string(), z.union([Value, SelectionRef])).default({}),
})
export const RunPart = z.strictObject({ ...binding, action: z.literal("run_part"), params: RunPartParams })

export const EditParams = z.strictObject({
  field: z.string().min(1),
  records: SelectionRef.nullable().optional(),
  value: Value.nullable().optional(),
})
export const Edit = z.strictObject({ ...binding, action: z.literal("edit"), params: EditParams })

export const MoveStageParams = z.strictObject({
  records: SelectionRef.nullable().optional(),
  stage: Value.nullable().optional(),
})
export const MoveStage = z.strictObject({ ...binding, action: z.literal("move_stage"), params: MoveStageParams.prefault({}) })

export const AddParams = z.strictObject({ values: z.record(z.string(), Value).default({}) })
export const Add = z.strictObject({ ...binding, action: z.literal("add"), params: AddParams.prefault({}) })

export const AnswerParams = z.strictObject({ interaction: Value.default({ $item: "interaction" }) })
export const Answer = z.strictObject({ ...binding, action: z.literal("answer"), params: AnswerParams.prefault({}) })

export const OpenParams = z.strictObject({
  record: ItemRef.nullable().optional(),
  section: z.string().nullable().optional(),
  url: z.string().regex(/^[A-Za-z_][A-Za-z0-9_ ]*$/).nullable().optional(),
})
export const Open = z.strictObject({ ...binding, action: z.literal("open"), params: OpenParams })

export const AskParams = z.strictObject({ prompt: z.string().min(1) })
export const Ask = z.strictObject({ ...binding, action: z.literal("ask"), params: AskParams })

export const ViewParams = z.strictObject({
  state: z.string().regex(STATE_PATH),
  value: z.union([Scalar, ItemRef]).nullable().optional(),
})
export const View = z.strictObject({ ...binding, action: z.literal("view"), params: ViewParams })

export const ExportParams = z.strictObject({ section: z.string().nullable().optional() })
export const Export = z.strictObject({ ...binding, action: z.literal("export"), params: ExportParams.prefault({}) })

export const Binding = z.discriminatedUnion("action", [RunPart, Edit, MoveStage, Add, Answer, Open, Ask, View, Export])
export type Binding = z.infer<typeof Binding>

export const ActionItem = z.strictObject({ label: z.string().min(1), press: Binding, visible: Visible.nullable().optional() })
export type ActionItem = z.infer<typeof ActionItem>

// ── Blocks ──────────────────────────────────────────────────────────────────

const block = { visible: Visible.nullable().optional(), on: z.record(z.string(), Binding).default({}) }
const children = z.array(z.string()).min(1)

export const GridProps = z.strictObject({ columns: z.union([z.literal(2), z.literal(3)]).default(2) })
export const Tab = z.strictObject({ label: z.string().min(1), value: Scalar })
export const TabsProps = z.strictObject({ tabs: z.array(Tab).min(2), state: z.string().regex(STATE_PATH) })
export const TextProps = z.strictObject({ text: z.string().nullable().optional(), source: z.string().nullable().optional() })
export const StatProps = z.strictObject({
  label: z.string().min(1),
  source: z.string(),
  tone: z.enum(["plain", "warn", "good"]).default("plain"),
})
export const StagesProps = z.strictObject({ source: z.string() })
export const TrendProps = z.strictObject({ label: z.string().min(1), source: z.string() })
export const BreakdownProps = z.strictObject({
  label: z.string().min(1),
  source: z.string(),
  as: z.enum(["bars", "donut"]).default("bars"),
})
export const TableProps = z.strictObject({
  source: z.string(),
  columns: z.array(z.string()).min(1),
  sort: Sort.nullable().optional(),
  actions: z.array(ActionItem).default([]),
  select: z.boolean().default(false),
})
export const BoardProps = z.strictObject({
  source: z.string(),
  group: z.string().default("stage"),
  card: z.array(z.string()).min(1).max(4),
  actions: z.array(ActionItem).default([]),
})
export const CardsProps = z.strictObject({
  source: z.string(),
  fields: z.array(z.string()).min(2).max(4),
  actions: z.array(ActionItem).default([]),
})
export const TimelineProps = z.strictObject({
  source: z.string(),
  by: z.string().default("updated"),
  fields: z.array(z.string()).default([]),
})
export const QueueProps = z.strictObject({ source: z.string(), actions: z.array(ActionItem).default([]) })
export const SubTableProps = z.strictObject({ field: z.string(), columns: z.array(z.string()).min(1) })
export const FormProps = z.strictObject({ label: z.string().min(1), fields: z.array(z.string()).min(1) })
export const ButtonProps = z.strictObject({ label: z.string().min(1), scope: z.enum(["page", "row"]).default("page") })

export const Page = z.strictObject({ ...block, type: z.literal("Page"), children })
export const Row = z.strictObject({ ...block, type: z.literal("Row"), children })
export const Grid = z.strictObject({ ...block, type: z.literal("Grid"), children, props: GridProps.prefault({}) })
export const Tabs = z.strictObject({ ...block, type: z.literal("Tabs"), children, props: TabsProps })
export const Text = z.strictObject({ ...block, type: z.literal("Text"), props: TextProps })
export const Stat = z.strictObject({ ...block, type: z.literal("Stat"), props: StatProps })
export const Stages = z.strictObject({ ...block, type: z.literal("Stages"), props: StagesProps })
export const Trend = z.strictObject({ ...block, type: z.literal("Trend"), props: TrendProps })
export const Breakdown = z.strictObject({ ...block, type: z.literal("Breakdown"), props: BreakdownProps })
export const Table = z.strictObject({ ...block, type: z.literal("Table"), props: TableProps })
export const Board = z.strictObject({ ...block, type: z.literal("Board"), props: BoardProps })
export const Cards = z.strictObject({ ...block, type: z.literal("Cards"), props: CardsProps })
export const Timeline = z.strictObject({ ...block, type: z.literal("Timeline"), props: TimelineProps })
export const Queue = z.strictObject({ ...block, type: z.literal("Queue"), props: QueueProps })
export const SubTable = z.strictObject({ ...block, type: z.literal("SubTable"), props: SubTableProps })
export const Form = z.strictObject({ ...block, type: z.literal("Form"), props: FormProps })
export const Button = z.strictObject({ ...block, type: z.literal("Button"), props: ButtonProps })
export const Attachments = z.strictObject({ ...block, type: z.literal("Attachments") })

export const Element = z.discriminatedUnion("type", [
  Page, Row, Grid, Tabs, Text, Stat, Stages, Trend, Breakdown, Table, Board,
  Cards, Timeline, Queue, SubTable, Form, Button, Attachments,
])
export type Element = z.infer<typeof Element>

export const Layout = z.strictObject({
  root: z.string(),
  elements: z.record(z.string(), Element),
  state: z.record(z.string(), Scalar.nullable()).default({}),
})
export type Layout = z.infer<typeof Layout>

export const Detail = z.strictObject({
  fields: z.array(z.string()).default([]),
  history: z.boolean().default(false),
  attachments: z.boolean().default(false),
  comments: z.boolean().default(false),
  subtables: z.array(z.string()).default([]),
  related: z.array(z.string()).default([]),
  actions: z.array(ActionItem).default([]),
})
export type Detail = z.infer<typeof Detail>

export const Interface = z.strictObject({
  sources: z.record(z.string(), Source).default({}),
  layout: Layout,
  detail: Detail.nullable().optional(),
})
export type Interface = z.infer<typeof Interface>

/** Every `$defs` entry by its schema name — what the golden check iterates. */
export const DEFS: Record<string, z.ZodType> = {
  ItemRef, StateRef, RoleRef, SelectionRef, StateIs,
  Eq, In, Empty, NotEmpty, Gt, Lt, OlderThan, NewerThan, Within,
  Sort, Records, Aggregate, Series, Groups, History, Related, Latest,
  Confirm, AskField,
  RunPartParams, RunPart, EditParams, Edit, MoveStageParams, MoveStage, AddParams, Add,
  AnswerParams, Answer, OpenParams, Open, AskParams, Ask, ViewParams, View, ExportParams, Export,
  ActionItem,
  GridProps, Tab, TabsProps, TextProps, StatProps, StagesProps, TrendProps, BreakdownProps,
  TableProps, BoardProps, CardsProps, TimelineProps, QueueProps, SubTableProps, FormProps, ButtonProps,
  Page, Row, Grid, Tabs, Text, Stat, Stages, Trend, Breakdown, Table, Board,
  Cards, Timeline, Queue, SubTable, Form, Button, Attachments,
  Layout, Detail,
}
