import { apiGet, apiPost } from "@/lib/api/client"

/** Mirrors the backend's NotificationSeverity — the bell groups on this. */
export type NotificationSeverity = "action_required" | "failure" | "success" | "account"

export type Notification = {
  id: string
  kind: string
  severity: NotificationSeverity
  title: string
  body: string | null
  entityType: string | null
  entityId: string | null
  /** >1 means this row stands for several occurrences of the same cause. */
  occurrenceCount: number
  lastOccurredAt: string
  readAt: string | null
  expiresAt: string | null
}

export type NotificationFeed = {
  items: Notification[]
  /** Unread across every severity, not just the filtered page — it is the badge. */
  unreadCount: number
}

type NotificationWire = {
  id: string
  kind: string
  severity: NotificationSeverity
  title: string
  body: string | null
  entity_type: string | null
  entity_id: string | null
  occurrence_count: number
  last_occurred_at: string
  read_at: string | null
  expires_at: string | null
}

function toNotification(raw: NotificationWire): Notification {
  return {
    id: raw.id,
    kind: raw.kind,
    severity: raw.severity,
    title: raw.title,
    body: raw.body,
    entityType: raw.entity_type,
    entityId: raw.entity_id,
    occurrenceCount: raw.occurrence_count,
    lastOccurredAt: raw.last_occurred_at,
    readAt: raw.read_at,
    expiresAt: raw.expires_at,
  }
}

export async function getNotifications(
  accountId: string,
  { severity, limit = 50 }: { severity?: NotificationSeverity; limit?: number } = {},
): Promise<NotificationFeed> {
  const raw = await apiGet<{ items: NotificationWire[]; unread_count: number }>(
    `/api/v1/notifications/inbox/${encodeURIComponent(accountId)}`,
    { params: { severity, limit } },
  )
  return { items: raw.items.map(toNotification), unreadCount: raw.unread_count }
}

/** Omit `ids` to mark the whole feed read — what the panel's footer does. */
export async function markNotificationsRead(accountId: string, ids?: string[]): Promise<number> {
  const raw = await apiPost<{ marked: number }>(
    `/api/v1/notifications/inbox/${encodeURIComponent(accountId)}/read`,
    { notification_ids: ids ?? null },
  )
  return raw.marked
}
