import { apiGet } from "@/lib/api/client"
import type { Page, TemplateCategory } from "@/lib/api/types"
import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import type { ClarificationItem } from "@/lib/sdk/contract/interactions"
import type { WorkflowKind } from "@/lib/sdk/contract/workflow-json"

export type TemplateListItemOut = {
  id: string
  name: string
  slug: string
  description: string | null
  category: string
  /** What the template's document IS — derived server-side from its
   *  `schemaVersion`, not a topic. `category` above is the topic. */
  kind: WorkflowKind
  status: string
  is_featured: boolean
  tags: string[]
  estimated_time: string | null
  /** How big it is and what it touches — computed from the template's own
   *  document, so a card shows the same facts an app's card does without a
   *  request per card. */
  step_count: number
  required_connectors: string[]
  /** The first few step names, for the card's "what you get" list. */
  step_labels: string[]
}

export type TemplatePreviewOut = {
  id: string
  name: string
  description: string | null
  estimated_time: string | null
  tags: string[]
  required_connectors: string[]
  category: string
  step_count: number
  step_labels: string[]
}

export type TemplateDetailOut = {
  id: string
  name: string
  slug: string
  description: string | null
  category: string
  /** What the template's document IS — derived server-side from its
   *  `schemaVersion`, not a topic. `category` above is the topic. */
  kind: WorkflowKind
  status: string
  is_featured: boolean
  tags: string[]
  estimated_time: string | null
  required_connectors: string[]
  workflow_json: object
}

export type ListTemplatesParams = {
  category?: TemplateCategory
  kind?: WorkflowKind
  /** Only the promoted few. Server-side, so a caller that shows three cards asks
   *  for three rather than fetching a hundred and sorting them itself. */
  featured?: boolean
  cursor?: string
  limit?: number
}

/** GET /api/v1/templates — paginated template catalog. `total` on the page is
 *  the size of the whole filtered set, which is the only honest source for a
 *  count: `items.length` is the page size, and equals the total only by luck. */
export async function listTemplates(
  params: ListTemplatesParams = {},
): Promise<Page<TemplateListItemOut>> {
  return apiGet<Page<TemplateListItemOut>>("/api/v1/templates", {
    params: {
      category: params.category,
      kind: params.kind,
      // The query layer takes strings and numbers; `undefined` drops the param,
      // which is what "no preference" has to mean — sending `false` asks for the
      // NOT-featured ones.
      featured: params.featured === undefined ? undefined : String(params.featured),
      cursor: params.cursor,
      limit: params.limit ?? 20,
    },
  })
}

/** GET /api/v1/templates/{id}/preview */
export async function getTemplatePreview(templateId: string): Promise<TemplatePreviewOut> {
  return apiGet<TemplatePreviewOut>(`/api/v1/templates/${templateId}/preview`)
}

/** GET /api/v1/templates/{id} */
export async function getTemplate(templateId: string): Promise<TemplateDetailOut> {
  return apiGet<TemplateDetailOut>(`/api/v1/templates/${templateId}`)
}

/** The setup plan for a template — the same card chat shows, with no
 *  conversation behind it and no paused call to resume.
 *
 *  Deterministic, so a plain GET serves it: no turn, no stream, no model call,
 *  and the same answer every time. Submitting it is `runWorkflowOperations`
 *  with this `template_id` and the edited batch — exactly what chat's approve
 *  does. */
export type TemplateCardOut = {
  operations: WorkflowOperation[]
  changes: { index: number; op: string; label: string }[]
  missing: ClarificationItem[]
}

/** GET /api/v1/templates/{id}/card */
export async function getTemplateCard(templateId: string): Promise<TemplateCardOut> {
  return apiGet<TemplateCardOut>(`/api/v1/templates/${templateId}/card`)
}
