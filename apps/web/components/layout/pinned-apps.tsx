"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { useQuery } from "@tanstack/react-query"

import {
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar"
import { AppGlyph } from "@/components/ui/app-glyph"
import { listApps } from "@/lib/api/apps"
import { appUrl } from "@/lib/app-urls"

/**
 * Apps the team pinned, in the nav.
 *
 * A live app was three clicks away — Apps, the app, Open — every day, for the
 * people whose whole job is inside one. Pinned apps link straight to the
 * running surface, not to the management page: someone who opens "Stock Desk"
 * every morning wants the app, not its settings.
 *
 * Pins are per ACCOUNT, so everyone sees the same nav. That is deliberate: an
 * app is a team surface, and a nav that differed per person would make "it's in
 * the sidebar" untrue for whoever you said it to.
 *
 * Renders NOTHING when nothing is pinned — an empty labelled section teaches
 * you only that a feature exists.
 */
export function PinnedApps() {
  const pathname = usePathname()
  const { data } = useQuery({
    queryKey: ["apps"],
    queryFn: listApps,
    staleTime: 60_000,
  })

  const pinned = (data ?? []).filter((app) => app.pinned && app.status === "active")
  if (pinned.length === 0) return null

  return (
    <div className="mt-1 border-t border-sidebar-border pt-2">
      <p className="px-2 pb-1 text-[11px] font-medium uppercase tracking-wide text-sidebar-foreground/50 group-data-[collapsible=icon]:hidden">
        Apps
      </p>
      <SidebarMenu className="gap-0.5">
        {pinned.map((app) => {
          const href = appUrl(app.slug)
          return (
            <SidebarMenuItem key={app.id}>
              <SidebarMenuButton
                asChild
                isActive={pathname.startsWith(href)}
                tooltip={app.name}
              >
                <Link href={href}>
                  {/* The same tile the apps table and the app's own page show:
                      its glyph, on its colour. One renderer, so an app is
                      recognisable in the nav by the thing you picked for it. */}
                  <AppGlyph app={app} size="nav" />
                  <span className="truncate">{app.name}</span>
                </Link>
              </SidebarMenuButton>
            </SidebarMenuItem>
          )
        })}
      </SidebarMenu>
    </div>
  )
}
