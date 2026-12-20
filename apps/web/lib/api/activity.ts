import { apiGet } from "@/lib/api/client"

/**
 * The product-wide activity log — who did what, to what, and where.
 *
 * One route for every surface, narrowed by query. `actor_user_id` is an ID, not
 * a name: names live behind PII encryption on the server, and every surface
 * renders "you" or "a teammate" by comparing it with the signed-in user.
 */
export type ActivityEvent = {
  id: string
  action: string
  subject_type: string
  subject_id: string
  subject_label: string | null
  summary: string
  actor_user_id: string | null
  actor_kind: string
  actor_label: string | null
  app_id: string | null
  workflow_id: string | null
  run_id: string | null
  details: Record<string, unknown>
  created_at: string
}

export async function listActivity(params: {
  appId?: string
  workflowId?: string
  subjectType?: string
  subjectId?: string
  limit?: number
  before?: string
}): Promise<ActivityEvent[]> {
  return apiGet<ActivityEvent[]>("/api/v1/activity", {
    params: {
      app_id: params.appId,
      workflow_id: params.workflowId,
      subject_type: params.subjectType,
      subject_id: params.subjectId,
      limit: params.limit ?? 25,
      before: params.before,
    },
  })
}
