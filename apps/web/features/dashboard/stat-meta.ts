import {
  Blocks,
  Activity,
  BadgeCheck,
  FileClock,
  PlayCircle,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react"

import type { StatId } from "@/lib/api/dashboard"

/** Extracted so the KPI card and anything else that renders a stat share one
 *  mapping — two copies would drift the moment a stat id is added. */
export const STAT_ICON: Record<StatId, LucideIcon> = {
  live: PlayCircle,
  runs: Activity,
  drafts: FileClock,
  apps: Blocks,
  action: TriangleAlert,
  success: BadgeCheck,
}
