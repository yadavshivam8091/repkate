"use client"

import Link from "next/link"

import { cn } from "@/lib/utils"
import { AppMark } from "./app-glyph"

/**
 * The app's nav, built to the PLATFORM's measurements rather than its own.
 *
 * Every number here is copied from `sidebarMenuButtonVariants` in
 * components/ui/sidebar.tsx and `NavSectionBlock` in components/layout/Sidebar
 * — h-8 items, size-3.5 glyphs, gap-2, rounded-md, gap-0.5 between items, and
 * an active state that is a filled row with an accent LABEL rather than a left
 * border. The app rail had drifted to 13px text, size-3 glyphs and a 2px left
 * rule, which is the same drift `PageHeading` exists to prevent: reading the
 * same control at two sizes makes it feel like two products.
 *
 * Not the shadcn Sidebar component itself: that carries a provider, collapse
 * state, cookies and a keyboard shortcut, none of which an app surface has.
 * The measurements are what has to match, not the machinery.
 */

/** Copied verbatim from the platform's nav item, minus the collapse variants.
 *  Exported so `AddSectionEntry` wears the same row as the links beside it —
 *  a second copy of these numbers is how a rail starts looking assembled. */
export const ITEM =
  "flex h-8 w-full items-center gap-2 overflow-hidden rounded-md p-2 text-left " +
  "text-sm ring-sidebar-ring outline-hidden transition-colors " +
  "hover:bg-sidebar-accent hover:text-sidebar-accent-foreground " +
  "focus-visible:ring-2 [&_svg]:size-3.5 [&_svg]:shrink-0 " +
  "[&>span:nth-child(2)]:truncate"

export const ITEM_ACTIVE =
  "bg-sidebar-accent font-medium text-primary [&_svg]:text-primary " +
  // While `Add section` owns the body, the page's own link is no longer what
  // you are looking at — two lit rows in one rail is a rail that has lost
  // track of itself. See `AddSectionEntry`, which sets the flag.
  "group-data-picking/rail:bg-transparent group-data-picking/rail:font-normal " +
  "group-data-picking/rail:text-sidebar-foreground group-data-picking/rail:[&_svg]:text-current"
export const ITEM_REST = "text-sidebar-foreground"

export function Rail({ children }: { children: React.ReactNode }) {
  return (
    // Sticky and full height, so the nav stays put while the page scrolls under
    // it. It scrolls on its OWN axis only when it has more entries than fit —
    // an app with twenty sections must still be able to reach the last one.
    <nav className="group/rail sticky top-0 flex h-screen w-64 shrink-0 flex-col gap-2 overflow-y-auto border-r border-sidebar-border bg-sidebar px-2 py-3">
      {children}
    </nav>
  )
}

/** The app's identity, at the head of the rail — its glyph and whose data this
 *  is. h-16 matches the platform's SidebarHeader, so the app name sits on the
 *  same baseline as the platform's own wordmark.
 *
 *  The glyph goes through `AppMark`, which knows the author's glyph keys and
 *  the platform picker's, and paints the tile in the app's own accent. */
export function RailBrand({
  app,
  owner,
}: {
  app: { id: string; name: string; icon?: string | null; accent?: string | null }
  owner: string | null
}) {
  const { name } = app
  return (
    <div className="flex h-16 shrink-0 items-center gap-2 border-b border-sidebar-border px-2">
      <AppMark app={app} />
      <span className="min-w-0">
        <span className="block truncate text-sm font-semibold">{name}</span>
        {/* The business, or the person — same slot either way, so an individual
            account needs no second layout. */}
        {owner ? (
          <span className="block truncate text-xs text-sidebar-foreground/60">{owner}</span>
        ) : null}
      </span>
    </div>
  )
}

export function RailGroup({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col">
      <span className="px-2 pb-1 text-label-sm font-medium tracking-[0.09em] text-sidebar-foreground/55 uppercase">
        {label}
      </span>
      <div className="flex flex-col gap-0.5">{children}</div>
    </div>
  )
}

export function RailLink({
  href,
  icon,
  label,
  count,
  tone = "plain",
  current = false,
  external = false,
  onClick,
  focusOnOpen,
}: {
  href: string
  icon: React.ReactNode
  label: string
  /** A count earns its place only when there is something to count. */
  count?: number | null
  tone?: "plain" | "urgent"
  current?: boolean
  /** Marks a link that leaves the app — see `LeaveDialog`. */
  external?: boolean
  onClick?: () => void
  /** Inside the builder's frame: opening this section also points the chat
   *  at it. Data, not a callback — the shell that renders the rail is a
   *  server component and cannot hand functions across. */
  focusOnOpen?: { sectionId: string; name: string }
}) {
  const body = (
    <>
      {icon}
      <span>{label}</span>
      {count ? (
        <span
          className={cn(
            "ml-auto shrink-0 text-xs tabular-nums",
            tone === "urgent" ? "font-semibold text-error" : "text-sidebar-foreground/60",
          )}
        >
          {count}
        </span>
      ) : null}
      {external ? (
        <span aria-hidden className="ml-auto shrink-0 text-xs text-sidebar-foreground/50">
          ↗
        </span>
      ) : null}
    </>
  )
  const className = cn(ITEM, current ? ITEM_ACTIVE : ITEM_REST)

  // A link that leaves the app is a button: it has to ask first.
  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={cn(className, "cursor-pointer")}>
        {body}
      </button>
    )
  }
  return (
    <Link
      href={href}
      aria-current={current ? "page" : undefined}
      className={className}
      onClick={
        focusOnOpen
          ? () =>
              window.parent.postMessage(
                { type: "repkate:focus-section", ...focusOnOpen },
                "*",
              )
          : undefined
      }
    >
      {body}
    </Link>
  )
}
