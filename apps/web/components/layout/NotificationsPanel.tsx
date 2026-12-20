"use client"

import { useState } from "react"
import { AlertTriangle, Check, ClipboardCheck, Info, X } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent } from "@/components/ui/sheet"
import { useNotifications } from "@/features/notifications/use-notifications"
import type { Notification, NotificationSeverity } from "@/lib/api/notifications"
import { relativeTime } from "@/lib/format"
import { TONE_CHIP, type Tone } from "@/lib/tone"
import { cn } from "@/lib/utils"

type Tab = "all" | "alerts" | "runs"

/** Tabs filter by severity; "all" passes undefined so the server returns everything. */
const TAB_SEVERITY: Record<Tab, NotificationSeverity | undefined> = {
  all: undefined,
  alerts: "action_required",
  runs: "failure",
}

const ICON_META: Record<NotificationSeverity, { icon: typeof AlertTriangle; tone: Tone }> = {
  failure: { icon: AlertTriangle, tone: "error" },
  action_required: { icon: ClipboardCheck, tone: "neutral" },
  success: { icon: Check, tone: "success" },
  account: { icon: Info, tone: "neutral" },
}

const TABS: { id: Tab; label: string }[] = [
  { id: "all", label: "All" },
  { id: "alerts", label: "Alerts" },
  { id: "runs", label: "Runs" },
]

export function NotificationsPanel({
  open,
  onClose,
}: {
  open: boolean
  onClose: () => void
}) {
  const [tab, setTab] = useState<Tab>("all")
  // Only polls while the sheet is open — a closed bell does not need a feed,
  // and TopNav owns the badge count separately.
  const { items, unreadCount, markAllRead, isLoading } = useNotifications(
    TAB_SEVERITY[tab],
    open,
  )

  const newItems = items.filter((n) => n.readAt === null)
  const earlierItems = items.filter((n) => n.readAt !== null)

  return (
    <Sheet open={open} onOpenChange={(v) => !v && onClose()}>
      <SheetContent
        side="right"
        className="flex !w-[520px] flex-col gap-0 p-0 !max-w-[520px] [&>button]:hidden"
      >
        {/* Header */}
        <div className="flex shrink-0 items-center justify-between border-b border-outline-variant/40 px-5 py-4">
          <div className="flex items-center gap-2.5">
            <h2 className="text-lg font-semibold text-on-surface">Notifications</h2>
            {unreadCount > 0 && (
              <Badge className="rounded-full bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                {unreadCount} new
              </Badge>
            )}
          </div>
          <Button variant="ghost" size="icon" className="size-8 rounded-full" onClick={onClose}>
            <X />
          </Button>
        </div>

        {/* Tabs */}
        <div className="flex shrink-0 border-b border-outline-variant/40 px-2">
          {TABS.map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id)}
              className={cn(
                "-mb-px border-b-2 px-3 py-3 text-sm transition-colors",
                tab === t.id
                  ? "border-primary font-medium text-on-surface"
                  : "border-transparent text-on-surface-variant hover:text-on-surface",
              )}
            >
              {t.label}
            </button>
          ))}
        </div>

        {/* Notifications list */}
        <div className="flex-1 overflow-y-auto">
          {newItems.length > 0 && (
            <>
              <SectionLabel label="NEW" />
              {newItems.map((n) => (
                <NotificationRow key={n.id} notification={n} />
              ))}
            </>
          )}
          {earlierItems.length > 0 && (
            <>
              <SectionLabel label="EARLIER" />
              {earlierItems.map((n) => (
                <NotificationRow key={n.id} notification={n} />
              ))}
            </>
          )}
          {isLoading && items.length === 0 && (
            <p className="py-16 text-center text-sm text-on-surface-variant">Loading…</p>
          )}
          {!isLoading && items.length === 0 && (
            <p className="py-16 text-center text-sm text-on-surface-variant">
              You&apos;re all caught up — no notifications.
            </p>
          )}
        </div>

        {/* Footer */}
        <button
          onClick={() => markAllRead()}
          className="flex shrink-0 items-center gap-2 border-t border-outline-variant/40 px-5 py-3.5 text-sm text-on-surface-variant transition-colors hover:text-on-surface"
        >
          <Check className="size-4" />
          Mark all as read
        </button>
      </SheetContent>
    </Sheet>
  )
}

function SectionLabel({ label }: { label: string }) {
  return (
    <div className="bg-surface-container-low px-5 py-2 text-[11px] font-semibold tracking-widest text-on-surface-variant">
      {label}
    </div>
  )
}

function NotificationRow({ notification: n }: { notification: Notification }) {
  const meta = ICON_META[n.severity] ?? ICON_META.failure
  const Icon = meta.icon
  // A collapsed row stands for many occurrences; saying so is the difference
  // between "it failed" and "it has been failing all morning".
  const repeats = n.occurrenceCount > 1 ? ` · ${n.occurrenceCount}×` : ""

  return (
    <div className="border-b border-outline-variant/20 px-5 py-4 transition-colors hover:bg-surface-container-low">
      <div className="flex gap-3">
        <div
          className={cn(
            "mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-full",
            TONE_CHIP[meta.tone],
          )}
        >
          <Icon className="size-4" />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-2">
            <span className="text-sm font-semibold leading-snug text-on-surface">{n.title}</span>
            <span className="shrink-0 text-xs text-on-surface-variant">
              {relativeTime(n.lastOccurredAt)}
              {repeats}
            </span>
          </div>
          {n.body && (
            <p className="mt-1 text-sm leading-snug text-on-surface-variant">{n.body}</p>
          )}
        </div>
      </div>
    </div>
  )
}
