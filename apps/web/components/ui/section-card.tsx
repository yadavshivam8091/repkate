"use client"

/**
 * SectionCard — the standard dashboard/detail section container:
 * Card + header row (icon · title · optional action) with bottom border,
 * then content. Replaces seven per-feature copies of the same JSX.
 *
 *   <SectionCard icon={Clock3} title="Activity" action={<Badge>Filter</Badge>}>
 *     …rows…
 *   </SectionCard>
 */

import type { LucideIcon } from "lucide-react"
import type { ReactNode } from "react"

import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { cn } from "@/lib/utils"

/** The dashboard's section shell look (exported for bare-Card edge cases). */
export const SECTION_CARD_CLASSES =
  "ring-foreground/[0.06] transition-shadow duration-150 hover:shadow-md"

export function SectionCard({
  icon: Icon,
  title,
  action,
  children,
  className,
  contentClassName,
}: {
  icon?: LucideIcon
  title: ReactNode
  action?: ReactNode
  children: ReactNode
  className?: string
  contentClassName?: string
}) {
  return (
    <Card className={cn("pt-0", SECTION_CARD_CLASSES, className)}>
      <CardHeader className="flex flex-row items-center justify-between gap-2 border-b border-outline-variant/70 bg-surface-container/50 pt-(--card-spacing)">
        <div className="flex items-center gap-2">
          {Icon ? <Icon className="size-4 shrink-0 text-on-surface-variant" /> : null}
          {/* div (not span) so a title+subtitle stack nests validly; a plain
              string still renders identically since this class only supplies
              the default look — a stacked child's own classes override it. */}
          <div className="ui-panel-title">{title}</div>
        </div>
        {action}
      </CardHeader>
      <CardContent className={cn("pt-3", contentClassName)}>{children}</CardContent>
    </Card>
  )
}
