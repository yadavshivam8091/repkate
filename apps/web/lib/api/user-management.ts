import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/api/client"

export type SystemRoleKey = "owner" | "admin" | "member"
export type AccountRole = SystemRoleKey
export type MembershipStatus = "invited" | "active" | "suspended"
export type AccountType = "individual" | "organization"

export type AccountStatus =
  | "active"
  | "suspended"
  | "deactivated"
  | "deletion_requested"
  | "deleted"

export type AccountOut = {
  id: string
  account_type: AccountType
  /** `deletion_requested` is the reversible window the Danger Zone reads. */
  status: AccountStatus
  email: string
  phone: string | null
  country: string
  is_email_verified: boolean
  is_phone_verified: boolean
  company_name: string | null
  company_size: string | null
  gst_number: string | null
  created_at: string
}

export type UserProfileOut = {
  first_name: string | null
  last_name: string | null
  phone: string | null
  avatar_ref: string | null
  timezone: string
}

/**
 * One membership, as `/auth/me` and `PATCH /auth/members/{id}` return it.
 *
 * Checked against the live payload: the keys are `id` and `joined_at`. This
 * declared `membership_id` and `created_at` as REQUIRED, which the endpoint has
 * never sent — the member DIRECTORY sends `membership_id` (see
 * `MemberDirectoryOut`) and the two shapes had been conflated, so anything
 * reading `me.membership.membership_id` got `undefined` while the compiler
 * promised a string.
 */
export type MembershipOut = {
  id: string
  account_id: string
  user_id: string
  role_id: string
  role_key: AccountRole | string
  role?: AccountRole
  status: MembershipStatus | string
  joined_at: string | null
}

/**
 * The signed-in user — `GET /auth/me`, and the one definition of it.
 *
 * There were three: this one, a narrower structural copy in `api/settings.ts`,
 * and a fourth-field variant in `api-client.ts` for the server-side auth path.
 * Three declarations of one endpoint is three chances to be wrong about it, and
 * two of them were: one omitted `platform_role`, the other `permissions`.
 */
export type MeOut = {
  id: string
  email: string
  is_active: boolean
  account: AccountOut
  profile: UserProfileOut
  membership: MembershipOut
  permissions?: string[]
  /** Set only for platform staff; null for every customer account. */
  platform_role: string | null
  created_at: string
}

export type MemberDirectoryOut = {
  membership_id: string
  user_id: string
  role_id: string
  role_key: AccountRole | string
  role?: AccountRole
  first_name: string | null
  last_name: string | null
  avatar_ref: string | null
  email: string | null
  status: MembershipStatus | null
  can_create_workflows?: boolean | null
}

export type UserProfileUpdate = Partial<
  Pick<UserProfileOut, "first_name" | "last_name" | "phone" | "avatar_ref" | "timezone">
>

export type MembershipUpdate = {
  role_id?: string
  status?: Exclude<MembershipStatus, "invited">
}

export type InvitationCreate = {
  email: string
  role_id?: string | null
}

export type InvitationCreatedOut = {
  id: string
  email: string
  role_id: string
  expires_at: string
  invitation_token: string
}

export type InvitationDeliveryOut = {
  invitation: InvitationCreatedOut
  email_delivery_id: string | null
}

export type MetadataOption = {
  value: string
  label: string
  description?: string | null
  key?: string | null
}

export type AuthMetadataOut = {
  account_types: MetadataOption[]
  member_roles: MetadataOption[]
  invitation_roles: MetadataOption[]
  membership_statuses: MetadataOption[]
}

export type PermissionOut = {
  id: string
  key: string
  category: string
  label: string
  description: string
  is_dangerous: boolean
  sort_order: number
}

export type RoleCreate = {
  name: string
  description: string
  permission_keys: string[]
}

export type RoleOut = {
  id: string
  key: string
  name: string
  description: string
  is_system: boolean
  is_editable: boolean
  sort_order: number
  permission_keys: string[]
}

/** `PasswordChangeRequest` — POST /auth/me/password (signed-in change). */
export type PasswordChangeRequest = {
  current_password: string
  new_password: string
}

/** `AccountUpdate` — PATCH /auth/me/account. Only account-level fields; email,
 *  phone and status have their own verified flows. */
export type AccountUpdate = {
  company_name?: string | null
  company_size?: string | null
  gst_number?: string | null
  country?: string
}

/** `AccountDeletionOut` — the pending-deletion window, if one is open. */
export type AccountDeletionOut = {
  status: string
  deletion_requested_at: string | null
}

/** POST /api/v1/auth/me/password — 204, or 401 when the current password is
 *  wrong. The session alone is not enough on purpose. */
export async function changePassword(body: PasswordChangeRequest): Promise<void> {
  await apiPost("/api/v1/auth/me/password", body)
}

/** PATCH /api/v1/auth/me/account — admin-gated account fields. */
export async function updateAccount(body: AccountUpdate): Promise<AccountOut> {
  return apiPatch<AccountOut>("/api/v1/auth/me/account", body)
}

/** POST /api/v1/auth/me/account/deletion-request — owner-only. Flags the
 *  account; deletes nothing by itself. */
export async function requestAccountDeletion(): Promise<AccountDeletionOut> {
  return apiPost<AccountDeletionOut>("/api/v1/auth/me/account/deletion-request", {})
}

/** DELETE /api/v1/auth/me/account/deletion-request — undo, inside the window. */
export async function cancelAccountDeletion(): Promise<AccountDeletionOut> {
  return apiDelete<AccountDeletionOut>("/api/v1/auth/me/account/deletion-request")
}

/** POST /api/v1/auth/members/remove-non-owners — suspends every membership
 *  except owners and the caller. Owner-only. */
export async function removeNonOwnerMembers(): Promise<{ removed: number }> {
  return apiPost<{ removed: number }>("/api/v1/auth/members/remove-non-owners", {})
}

export async function getAuthMetadata(): Promise<AuthMetadataOut> {
  return apiGet<AuthMetadataOut>("/api/v1/auth/metadata")
}

export async function listPermissions(): Promise<PermissionOut[]> {
  return apiGet<PermissionOut[]>("/api/v1/auth/permissions")
}

export async function listRoles(): Promise<RoleOut[]> {
  return apiGet<RoleOut[]>("/api/v1/auth/roles")
}

export async function createRole(body: RoleCreate): Promise<RoleOut> {
  return apiPost<RoleOut>("/api/v1/auth/roles", body)
}

export async function getCurrentUser(): Promise<MeOut> {
  return apiGet<MeOut>("/api/v1/auth/me")
}

export async function updateProfile(body: UserProfileUpdate): Promise<UserProfileOut> {
  return apiPatch<UserProfileOut>("/api/v1/auth/me/profile", body)
}

export async function listMembers(): Promise<MemberDirectoryOut[]> {
  return apiGet<MemberDirectoryOut[]>("/api/v1/auth/members")
}

export async function updateMember(
  membershipId: string,
  body: MembershipUpdate,
): Promise<MembershipOut> {
  return apiPatch<MembershipOut>(`/api/v1/auth/members/${membershipId}`, body)
}



export async function createInvitation(body: InvitationCreate): Promise<InvitationDeliveryOut> {
  return apiPost<InvitationDeliveryOut>("/api/v1/auth/invitations", body)
}

export async function resendInvitation(email: string): Promise<InvitationDeliveryOut> {
  return apiPost<InvitationDeliveryOut>("/api/v1/auth/invitations/resend", { email })
}

export type NotificationPrefs = {
  email_enabled: boolean
  in_app_enabled: boolean
  run_failed: boolean
  run_completed: boolean
  deploy_failed: boolean
}

export async function getNotificationPrefs(): Promise<NotificationPrefs> {
  return apiGet<NotificationPrefs>("/api/v1/auth/settings/notifications")
}

export async function updateNotificationPrefs(
  body: Partial<NotificationPrefs>,
): Promise<NotificationPrefs> {
  return apiPatch<NotificationPrefs>("/api/v1/auth/settings/notifications", body)
}
