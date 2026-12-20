import { AlertCircle, CircleAlert, Clock, KeyRound, LogIn, Plug } from "lucide-react"

import { Badge } from "@/components/ui/badge"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { formatTime } from "@/lib/format"
import type { InboxItem } from "@/workflow-app/server/api"
import { cn } from "@/lib/utils"
import { RespondForm } from "./respond-form"

const ICON = {
  approval: AlertCircle,
  code: KeyRound,
  sign_in: LogIn,
  connect: Plug,
  input: Clock,
}

/** Each kind gets its own hue, so the list reads as a legend rather than a wall
 *  of red — the platform's ActionRequiredCard rule, and for the same reason. */
const TONE = {
  approval: "bg-blue-500/10 text-blue-600 dark:text-blue-400",
  code: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
  sign_in: "bg-violet-500/10 text-violet-600 dark:text-violet-400",
  connect: "bg-violet-500/10 text-violet-600 dark:text-violet-400",
  input: "bg-surface-container-high text-on-surface-variant",
}

/**
 * Everything this app is waiting on a person for, soonest deadline first (the
 * server sorts — an OTP with 90 seconds outranks an approval with none). One
 * list for approvals, codes, sign-ins and reconnections, because to the person
 * they are one habit: the things only they can do.
 *
 * Drawn as the platform's `ActionRequiredCard` — same card, same bordered
 * header with a count badge, same per-kind icon chips. It was a bespoke amber
 * panel, which is the drift `PageHeading` exists to stop: the same idea should
 * not look like two different features on two surfaces.
 */
export function NeedsYou({
  items,
  appId,
  slug,
  canRespond,
}: {
  items: InboxItem[]
  appId: string
  slug: string
  canRespond: boolean
}) {
  // Hidden entirely when nothing is waiting: a healthy app gets a calm page
  // rather than an empty amber box.
  if (items.length === 0) return null

  return (
    <Card className="border-outline-variant pt-0 transition-shadow duration-150">
      <CardHeader className="flex flex-row items-center justify-between gap-2 border-b border-outline-variant/70 bg-surface-container/50 pt-(--card-spacing)">
        <div className="flex items-center gap-2">
          <CircleAlert className="size-4 text-rose-600 dark:text-rose-400" />
          <span className="ui-panel-title">Needs you</span>
        </div>
        <Badge className="rounded-full bg-surface-container-high text-xs font-medium text-on-surface-variant">
          {items.length} waiting
        </Badge>
      </CardHeader>
      <CardContent className="flex flex-col gap-1 pt-1">
        {items.map((item) => {
          const Icon = ICON[item.kind] ?? AlertCircle
          return (
            <div
              key={item.id}
              className="flex items-center gap-3 rounded-lg px-2 py-2.5 transition-colors hover:bg-surface-container-low"
            >
              <span
                className={cn(
                  "flex size-7 shrink-0 items-center justify-center rounded-md",
                  TONE[item.kind] ?? TONE.input,
                )}
              >
                <Icon className="size-3.5" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{item.title}</p>
                <p className="truncate text-xs text-on-surface-variant">
                  {[item.section_name, item.detail].filter(Boolean).join(" · ")}
                </p>
              </div>
              {item.expires_at ? (
                // A time, not a live countdown: a number frozen at render would
                // be wrong within the minute, and this page is server-rendered.
                <span className="shrink-0 text-xs whitespace-nowrap text-on-surface-variant tabular-nums">
                  by {formatTime(item.expires_at)}
                </span>
              ) : null}
              <RespondForm
                appId={appId}
                slug={slug}
                itemId={item.id}
                kind={item.kind}
                disabled={!canRespond}
              />
            </div>
          )
        })}
      </CardContent>
    </Card>
  )
}
