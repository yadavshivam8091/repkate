"use client"

import { useState } from "react"
import { useSession } from "next-auth/react"
import Link from "next/link"
import { Bell, LogOut, Settings, User } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { NotificationsPanel } from "@/components/layout/NotificationsPanel"
import { ThemeToggle } from "@/components/ui/theme-toggle"
import { platformUrl } from "@/lib/app-urls"

/**
 * The top bar's right cluster — the only client island in the shell.
 *
 * Notifications and the theme toggle are the platform's own components, used
 * unchanged: an app is a different SURFACE, not a different product, so the bell
 * a person already knows should behave identically here. The shell around it
 * stays server-rendered; only this needs state (a sheet that opens).
 */
export function AppChrome() {
  const [notificationsOpen, setNotificationsOpen] = useState(false)
  const { data: session } = useSession()
  // The avatar is the SIGNED-IN PERSON, not the app — it was being handed the
  // app's name, which put the app's initials on the account menu.
  const userLabel = session?.user?.name || session?.user?.email || "Account"
  const initials = userLabel
    .split(/\s+/)
    .map((part) => part[0])
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase()

  return (
    <>
      <div className="ml-auto flex items-center gap-0.5">
        <Button
          variant="ghost"
          size="icon"
          aria-label="Notifications"
          onClick={() => setNotificationsOpen(true)}
        >
          <Bell />
        </Button>
        <ThemeToggle />

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <button
              type="button"
              aria-label="Account"
              className="ml-1 grid size-7 place-items-center rounded-full bg-primary text-[11px] font-semibold text-primary-foreground"
            >
              {initials || <User className="size-3.5" />}
            </button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-52">
            <DropdownMenuLabel className="truncate font-normal text-muted-foreground">
              {userLabel}
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            {/* Same account, same settings — an app is a surface, not a tenant,
                so these go to the platform rather than duplicating it here. */}
            <DropdownMenuItem asChild>
              <Link href={platformUrl("/settings")}>
                <Settings className="size-3.5" />
                Settings
              </Link>
            </DropdownMenuItem>
            <DropdownMenuItem asChild>
              <Link href={platformUrl("/apps")}>
                <LogOut className="size-3.5" />
                Back to all apps
              </Link>
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </div>

      <NotificationsPanel
        open={notificationsOpen}
        onClose={() => setNotificationsOpen(false)}
      />
    </>
  )
}
