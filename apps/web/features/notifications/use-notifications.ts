"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"

import { useConnectionAccount } from "@/features/integrations/use-connection-account"
import {
  getNotifications,
  markNotificationsRead,
  type NotificationSeverity,
} from "@/lib/api/notifications"

/** One minute. Notifications are not a live stream — a minute late is fine, and
 *  a tighter loop just costs requests for every open tab. */
const POLL_MS = 60_000

/**
 * Polling is deliberately scoped to someone actually using the app:
 * `refetchIntervalInBackground` stays false (react-query's default), so the
 * timer stops when the tab loses focus and resumes on return. A laptop left
 * open overnight makes no requests.
 */
export function useNotifications(severity: NotificationSeverity | undefined, enabled: boolean) {
  const { data: accountId } = useConnectionAccount()
  const queryClient = useQueryClient()

  const query = useQuery({
    queryKey: ["notifications", accountId, severity ?? "all"],
    queryFn: () => getNotifications(accountId!, { severity }),
    enabled: Boolean(accountId) && enabled,
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: true,
    staleTime: POLL_MS,
  })

  const markAll = useMutation({
    mutationFn: () => markNotificationsRead(accountId!),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  })

  return {
    items: query.data?.items ?? [],
    unreadCount: query.data?.unreadCount ?? 0,
    isLoading: query.isLoading,
    markAllRead: markAll.mutate,
  }
}

/** Just the badge. Separate from the feed so the count stays current while the
 *  panel is closed, without fetching a list nobody is looking at. */
export function useUnreadNotificationCount() {
  const { data: accountId } = useConnectionAccount()

  const query = useQuery({
    queryKey: ["notifications", "unread-count", accountId],
    queryFn: () => getNotifications(accountId!, { limit: 1 }),
    enabled: Boolean(accountId),
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: true,
    staleTime: POLL_MS,
  })

  return query.data?.unreadCount ?? 0
}
