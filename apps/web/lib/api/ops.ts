import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api/client"
import type { Page } from "@/lib/api/types"
import type { TemplateDetailOut, TemplateListItemOut } from "@/lib/api/templates"

export type ListTemplatesForOpsParams = {
  status?: string
  category?: string
  cursor?: string
  limit?: number
}

/** GET /api/v1/ops/templates — every template, any status, any account. */
export async function listTemplatesForOps(
  params: ListTemplatesForOpsParams = {},
): Promise<Page<TemplateListItemOut>> {
  return apiGet<Page<TemplateListItemOut>>("/api/v1/ops/templates", {
    params: {
      status: params.status,
      category: params.category,
      cursor: params.cursor,
      limit: params.limit ?? 100,
    },
  })
}

/** GET /api/v1/ops/templates/{id} — full workflow_json, no account scoping. */
export async function getTemplateForOps(templateId: string): Promise<TemplateDetailOut> {
  return apiGet<TemplateDetailOut>(`/api/v1/ops/templates/${templateId}`)
}

/**
 * The words a customer reads on one template. Structure is deliberately absent:
 * `capabilityRef`, `input`, `when`, `next` and `on_failure` are authored in
 * `catalog/templates/` and checked by the mapping validator before a template can
 * ship, so editing them here would route around that check — and the change would
 * be overwritten the next time the catalogue is seeded. Text has no such
 * validator, which is exactly why it is the part worth editing live.
 */
export type TemplateEdit = {
  name?: string
  description?: string
  outcome?: string
  estimated_time?: string
  category?: string
  visible?: boolean
  steps?: { id: string; name?: string; purpose?: string; subject?: string; body?: string }[]
  inputs?: { name: string; label?: string; description?: string }[]
}

/** PATCH /api/v1/ops/templates/{id} — super_admin or ops_admin only. */
export async function editTemplateForOps(
  templateId: string,
  edit: TemplateEdit,
): Promise<TemplateDetailOut> {
  return apiPatch<TemplateDetailOut>(`/api/v1/ops/templates/${templateId}`, edit)
}

export type PlatformRole = "super_admin" | "ops_admin" | "ops_member" | "ops_viewer"

export type PlatformMembershipOut = {
  user_id: string
  email: string
  role: PlatformRole
  is_active: boolean
}

/** GET /api/v1/auth/internal/platform-memberships — super_admin only. */
export async function listPlatformMemberships(): Promise<PlatformMembershipOut[]> {
  return apiGet<PlatformMembershipOut[]>("/api/v1/auth/internal/platform-memberships")
}

/** POST /api/v1/auth/internal/platform-memberships — grant/change an ops role. */
export async function grantPlatformRole(
  email: string,
  role: PlatformRole,
): Promise<PlatformMembershipOut> {
  return apiPost<PlatformMembershipOut>("/api/v1/auth/internal/platform-memberships", {
    email,
    role,
  })
}

/** DELETE /api/v1/auth/internal/platform-memberships/{user_id} */
export async function revokePlatformRole(userId: string): Promise<void> {
  await apiDelete(`/api/v1/auth/internal/platform-memberships/${userId}`)
}
