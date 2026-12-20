"use client"

import { useState } from "react"
import { usePathname } from "next/navigation"

import Link from "next/link"
import { ArrowLeft, ChevronRight, PanelLeftClose, PanelLeftOpen } from "lucide-react"

import { getBreadcrumb, getPageTitle, getParentHref, topbarConfig } from "@/lib/navigation"
import { Button } from "@/components/ui/button"
import { useSidebar } from "@/components/ui/sidebar"
import { ThemeToggle } from "@/components/ui/theme-toggle"
import { LocaleSwitcher } from "@/components/layout/LocaleSwitcher"
import { NotificationsPanel } from "@/components/layout/NotificationsPanel"
import { useUnreadNotificationCount } from "@/features/notifications/use-notifications"

export function TopNav() {
  const pathname = usePathname()
  const pageTitle = getPageTitle(pathname)
  const { state, toggleSidebar } = useSidebar()
  const crumbs = getBreadcrumb(pathname)
  // Only a route BELOW a nav destination gets an arrow: a destination itself is
  // already one click away in the sidebar.
  const parentHref = crumbs.length > 1 ? getParentHref(pathname) : null
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const unreadCount = useUnreadNotificationCount()



  // Build sessions are a focused mode with their own header — hide the global topnav.
  if (pathname.startsWith("/chat/")) return null

  return (
    <>
      {/* White, continuous with the page below it — exactly what macOS Finder
          does: only the SIDEBAR is grey, and the toolbar belongs to the content
          pane. A single hairline rule separates them, so the topbar reads as
          part of the page rather than as a second grey band. */}
      <header className="sticky top-0 z-10 flex h-16 shrink-0 items-center gap-4 border-b border-border bg-background px-4 md:px-6">
        <div className="flex min-w-0 items-center gap-2">
          {/* THE sidebar toggle — one instance in the product. A PANEL glyph,
              not a chevron: sitting next to the back arrow, `<` and `←` read as
              two versions of the same control. */}
          <Button
            variant="ghost"
            size="icon-sm"
            className="-ml-1 shrink-0 text-muted-foreground"
            aria-label={state === "expanded" ? "Minimise sidebar" : "Maximise sidebar"}
            onClick={toggleSidebar}
          >
            {state === "expanded" ? (
              <PanelLeftClose />
            ) : (
              <PanelLeftOpen />
            )}
          </Button>

          {/* Back, rendered by the frame — never by a page. */}
          {parentHref ? (
            <Button
              variant="ghost"
              size="icon-sm"
              asChild
              className="shrink-0 text-muted-foreground"
            >
              <Link href={parentHref} aria-label="Back">
                <ArrowLeft />
              </Link>
            </Button>
          ) : null}

          {crumbs.length > 1 ? (
            <nav aria-label="Breadcrumb" className="flex min-w-0 items-center gap-1.5">
              {crumbs.map((crumb, i) => (
                <span key={`${crumb.label}-${i}`} className="flex min-w-0 items-center gap-1.5">
                  {i > 0 ? (
                    <ChevronRight
                      aria-hidden
                      className="size-3.5 shrink-0 text-muted-foreground/50"
                    />
                  ) : null}
                  {crumb.href ? (
                    <Link
                      href={crumb.href}
                      className="truncate text-sm text-muted-foreground hover:text-foreground hover:underline"
                    >
                      {crumb.label}
                    </Link>
                  ) : (
                    <span className="truncate text-sm font-semibold text-foreground">
                      {crumb.label}
                    </span>
                  )}
                </span>
              ))}
            </nav>
          ) : (
            <span className="truncate text-lg font-semibold">{pageTitle}</span>
          )}
        </div>

        {/* No centre slot. It held a "Search templates…" box that appeared
            only when the pathname was exactly `/templates` — a global control
            that changed shape on one route, and that would have silently
            stopped existing the moment that route became `/library/workflows`.
            A page's search belongs to the page. */}
        <div className="flex-1" />

        <div className="flex items-center gap-2">
          {/* Appearance and language sit together: both change how the app
              presents itself rather than what it shows, and both used to be
              duplicated down in the sidebar footer. */}
          <LocaleSwitcher />
          <ThemeToggle />

          {topbarConfig.actions.map((action) => (
            <Button
              key={action.id}
              variant="ghost"
              size="icon"
              className="relative rounded-full text-muted-foreground"
              aria-label={action.label}
              onClick={action.id === "notifications" ? () => setNotificationsOpen(true) : undefined}
            >
              <action.icon className="size-4" />
              {/* The bell's dot reflects real unread state; other actions keep
                  whatever the shell config declares. */}
              {(action.id === "notifications" ? unreadCount > 0 : action.hasDot) ? (
                <span className="absolute top-2 right-2 size-2 rounded-full bg-primary" />
              ) : null}
            </Button>
          ))}
        </div>
      </header>

      <NotificationsPanel
        open={notificationsOpen}
        onClose={() => setNotificationsOpen(false)}
      />
    </>
  )
}
