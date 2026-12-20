import { apiGet, apiPatch, apiPost } from "@/lib/api/client"
import type { MeOut } from "@/lib/api/user-management"

export type TeamRole = "owner" | "admin" | "member"

export type TeamMember = {
  id: string
  name: string
  email: string
  role: TeamRole
  status: "active" | "invited"
}

export type NotificationPrefs = {
  whatsappAlerts: boolean
  emailDigest: boolean
  runFailureAlerts: boolean
  inputRequiredAlerts: boolean
}

export type SettingsData = {
  profile: { fullName: string; email: string; phone: string }
  business: { name: string; gstNumber: string; state: string }
  notifications: NotificationPrefs
  team: { members: TeamMember[] }
}

type MemberDirectoryOut = {
  membership_id: string
  user_id: string
  role_key: TeamRole | string
  role?: TeamRole
  first_name: string | null
  last_name: string | null
  email: string | null
  status: "active" | "invited" | null
}

type NotificationPrefsOut = {
  whatsapp_alerts: boolean
  email_digest: boolean
  run_failure_alerts: boolean
  input_required_alerts: boolean
}

function memberName(m: MemberDirectoryOut): string {
  const parts = [m.first_name, m.last_name].filter(Boolean)
  return parts.length > 0 ? parts.join(" ") : (m.email ?? "Unknown")
}

export async function getSettings(): Promise<SettingsData> {
  const [me, members, notifPrefs] = await Promise.all([
    apiGet<MeOut>("/api/v1/auth/me"),
    apiGet<MemberDirectoryOut[]>("/api/v1/auth/members"),
    apiGet<NotificationPrefsOut>("/api/v1/auth/settings/notifications").catch(
      (): NotificationPrefsOut => ({
        whatsapp_alerts: false,
        email_digest: false,
        run_failure_alerts: true,
        input_required_alerts: true,
      }),
    ),
  ])

  const fullName = [me.profile.first_name, me.profile.last_name].filter(Boolean).join(" ")

  return {
    profile: {
      fullName,
      email: me.email,
      phone: me.profile.phone ?? "",
    },
    business: {
      name: me.account.company_name ?? "",
      gstNumber: me.account.gst_number ?? "",
      state: "",
    },
    notifications: {
      whatsappAlerts: notifPrefs.whatsapp_alerts,
      emailDigest: notifPrefs.email_digest,
      runFailureAlerts: notifPrefs.run_failure_alerts,
      inputRequiredAlerts: notifPrefs.input_required_alerts,
    },
    team: {
      members: members.map((m) => ({
        id: m.membership_id,
        name: memberName(m),
        email: m.email ?? "",
        role: ((m.role_key || m.role || "member") as TeamRole),
        status: (m.status ?? "active") as "active" | "invited",
      })),
    },
  }
}

export type UpdateProfileRequest = {
  first_name?: string | null
  last_name?: string | null
  phone?: string | null
}

export async function updateProfile(body: UpdateProfileRequest): Promise<void> {
  await apiPatch("/api/v1/auth/me/profile", body)
}

export async function updateNotificationPrefs(prefs: Partial<NotificationPrefs>): Promise<void> {
  await apiPatch("/api/v1/auth/settings/notifications", {
    whatsapp_alerts: prefs.whatsappAlerts,
    email_digest: prefs.emailDigest,
    run_failure_alerts: prefs.runFailureAlerts,
    input_required_alerts: prefs.inputRequiredAlerts,
  })
}

export async function createInvitation(
  email: string,
  role: Exclude<TeamRole, "owner">,
): Promise<void> {
  await apiPost("/api/v1/auth/invitations", { email, role_id: `role_${role}` })
}
