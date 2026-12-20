"use client"

import { useState } from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useTranslations } from "next-intl"
import {
  ChevronDown,
  ChevronRight,
  CircleAlert,
  KeyRound,
  PlayCircle,
  PlugZap,
  ShieldCheck,
  XCircle,
  type LucideIcon,
} from "lucide-react"

import type { ActionItem, ActionType } from "@/lib/api/dashboard"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { cn } from "@/lib/utils"

/**
 * Large content cards: soft resting border + a gentle hover lift only (no teal
 * fill, which clashes with their inner rows). Shared by the dashboard and the
 * settings page so the two stay pixel-identical.
 */
const SECTION_CARD = "border-outline-variant transition-shadow duration-150"

const ACTION_ICON: Record<ActionType, LucideIcon> = {
  missing_connection: PlugZap,
  gate_awaiting: ShieldCheck,
  failed_deploy: XCircle,
  expiring_credential: KeyRound,
}

/** Each type gets its OWN hue, so the list reads as a legend rather than a wall
 *  of red. `gate_awaiting` was `text-primary`, which resolves to #1d1d1f in the
 *  neutral theme — a near-black glyph sitting in a row of coloured ones. */
const ACTION_TONE: Record<ActionType, string> = {
  missing_connection: "bg-violet-500/10 text-violet-600 dark:text-violet-400",
  gate_awaiting: "bg-blue-500/10 text-blue-600 dark:text-blue-400",
  failed_deploy: "bg-rose-500/10 text-rose-600 dark:text-rose-400",
  expiring_credential: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
}

/** Rows shown before "Show all". Three stays a glanceable summary; past that
 *  the card becomes a queue and pushes the rest of the dashboard off screen. */
const ACTION_PREVIEW_COUNT = 3

export function ActionRequiredCard({ items }: { items: ActionItem[] }) {
  const t = useTranslations("dashboard")
  const [expanded, setExpanded] = useState(false)
  const hidden = Math.max(items.length - ACTION_PREVIEW_COUNT, 0)
  const shown = expanded ? items : items.slice(0, ACTION_PREVIEW_COUNT)
  return (
    <Card className={cn("pt-0", SECTION_CARD)}>
      <CardHeader className="flex flex-row items-center justify-between gap-2 border-b border-outline-variant/70 bg-surface-container/50 pt-(--card-spacing)">
        <div className="flex items-center gap-2">
          <CircleAlert className="size-4 text-rose-600 dark:text-rose-400" />
          <span className="ui-panel-title">{t("actionRequired.title")}</span>
        </div>
        <Badge className="rounded-full bg-surface-container-high text-xs font-medium text-on-surface-variant">
          {t("actionRequired.pending", { count: items.length })}
        </Badge>
      </CardHeader>
      <CardContent className="flex flex-col gap-1 pt-1">
        {items.length === 0 ? (
          <p className="py-6 text-center text-sm text-on-surface-variant">{t("actionRequired.empty")}</p>
        ) : (
          shown.map((item) => <ActionRow key={item.id} item={item} />)
        )}
        {/* The count stays in the header badge, so the total is never hidden —
            only the rows are. */}
        {hidden > 0 ? (
          <button
            type="button"
            onClick={() => setExpanded((open) => !open)}
            className="mt-1 flex items-center justify-center gap-1 rounded-lg py-2 text-xs font-medium text-on-surface-variant transition-colors hover:bg-surface-container-low hover:text-on-surface"
          >
            {expanded ? "Show less" : `Show ${hidden} more`}
            <ChevronDown
              className={cn("size-3.5 transition-transform", expanded && "rotate-180")}
            />
          </button>
        ) : null}
      </CardContent>
    </Card>
  )
}

function ActionRow({ item }: { item: ActionItem }) {
  const t = useTranslations("dashboard")
  const router = useRouter()
  const Icon = ACTION_ICON[item.type]
  // The WHOLE row is the target, not just the chevron at its right edge. The
  // backend already routes each item: a failed run to /runs/{id}, an approval
  // to the app that owns it. Rows without an href stay inert rather than
  // pretending to be clickable.
  const go = item.href ? () => router.push(item.href as string) : undefined
  return (
    <div
      onClick={go}
      role={go ? "link" : undefined}
      tabIndex={go ? 0 : undefined}
      onKeyDown={(event) => {
        if (go && (event.key === "Enter" || event.key === " ")) {
          event.preventDefault()
          go()
        }
      }}
      className={cn(
        "flex items-center gap-3 rounded-xl px-3 py-3 transition-colors",
        go && "cursor-pointer",
        item.actionable ? "bg-surface-container-low" : "hover:bg-surface-container-low",
      )}
    >
      <div className={cn("flex size-9 shrink-0 items-center justify-center rounded-lg", ACTION_TONE[item.type])}>
        <Icon className="size-4.5" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm font-semibold text-on-surface">{item.title}</div>
        <div className="truncate text-xs text-on-surface-variant">{item.detail}</div>
      </div>
      {item.actionable && item.href ? (
        <Button
 asChild
          size="sm"
          className="h-8 shrink-0"
          onClick={(event) => event.stopPropagation()}
        >
          <Link href={item.href}>
            {t("actionRequired.resume")}
            <PlayCircle />
          </Link>
        </Button>
      ) : item.href ? (
        <Link
          href={item.href}
          aria-label={item.title}
          className="flex size-7 shrink-0 items-center justify-center rounded-full text-on-surface-variant hover:bg-surface-container-high"
        >
          <ChevronRight className="size-4" />
        </Link>
      ) : null}
    </div>
  )
}
