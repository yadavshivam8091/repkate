"use client"

import { useState } from "react"
import { ExternalLink } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { platformUrl } from "@/lib/app-urls"

/**
 * Settings, and the sentence that has to come first.
 *
 * The rail used to link straight to the platform's settings page, which yanked
 * a person out of the app they were working in with no warning and no way back.
 * An app is a different surface, not a different product — but a surface change
 * still has to be announced, so this asks.
 *
 * It also draws the line that stops the two settings pages competing: what the
 * APP looks like (its name, address, section order) is Manage app; the ACCOUNT
 * (billing, team, connected accounts) is RepKate. Naming both here is what
 * makes the redirect feel like an answer rather than a dead end.
 */
export function LeaveForSettings({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false)

  return (
    <>
      <button
        type="button"
        onClick={() => setOpen(true)}
        className="flex h-8 w-full cursor-pointer items-center gap-2 overflow-hidden rounded-md p-2 text-left text-sm text-sidebar-foreground transition-colors outline-hidden hover:bg-sidebar-accent hover:text-sidebar-accent-foreground focus-visible:ring-2 [&_svg]:size-3.5 [&_svg]:shrink-0"
      >
        {children}
        <span className="truncate">Settings</span>
        <span aria-hidden className="ml-auto shrink-0 text-xs text-sidebar-foreground/50">
          ↗
        </span>
      </button>

      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Settings are managed in RepKate</DialogTitle>
            <DialogDescription>
              Your account, billing, team and connected accounts live in RepKate
              rather than inside this app. We&apos;ll take you there now.
            </DialogDescription>
          </DialogHeader>
          <p className="text-sm text-on-surface-variant">
            To rename this app, change its address or reorder its sections, use{" "}
            <span className="font-medium text-on-surface">Manage app</span> instead.
          </p>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)}>
              Stay here
            </Button>
            <Button asChild>
              <a href={platformUrl("/settings")}>
                Go to RepKate
                <ExternalLink />
              </a>
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
