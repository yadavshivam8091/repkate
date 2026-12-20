"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { signOut, useSession } from "next-auth/react"
import { useTranslations } from "next-intl"
import { ChevronDown, ChevronRight, LogOut, PanelLeftOpen, Plus } from "lucide-react"
import { useState } from "react"

import {
  createMenu,
  footerNav,
  navSections,
  appBrand,
  type NavGroup,
  type NavSection,
} from "@/lib/navigation"
import { CreateMenuContent } from "./create-menu"
import { PinnedApps } from "./pinned-apps"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
  SidebarMenuSub,
  SidebarMenuSubButton,
  SidebarMenuSubItem,
  SidebarRail,
  useSidebar,
} from "@/components/ui/sidebar"

/**
 * A labelled run of nav items that folds away. The header is the toggle, so
 * there is no separate hit target to hunt for; it hides entirely when the
 * whole sidebar is collapsed to icons, where a text label means nothing.
 *
 * Collapse state is deliberately LOCAL (not persisted): folding a group is a
 * "get this out of my way right now" gesture, and a fold that survives a
 * reload reads as items having gone missing.
 */
function NavSectionBlock({
  section,
  isActive,
  divided,
}: {
  section: NavSection
  isActive: (href: string) => boolean
  /** Rule above, separating this section from the one before it. */
  divided: boolean
}) {
  const t = useTranslations("nav")
  const [open, setOpen] = useState(!section.defaultCollapsed)
  // Never fold away the section you are standing in.
  const holdsActive = section.items.some(
    (item) =>
      isActive(item.href) || item.children?.some((child) => isActive(child.href))
  )
  const expanded = open || holdsActive

  return (
    <div
      className={
        divided
          ? "mt-1 flex flex-col gap-1 border-t border-sidebar-border/70 pt-3"
          : "flex flex-col gap-1"
      }
    >
      {section.label ? (
        // A LABEL that happens to toggle — not a control. No rounded pill, no
        // hover fill, no padding suggesting a hit area; the chevron only fades
        // in on hover, so the affordance is discoverable without the header
        // competing with the nav items under it.
        <button
          type="button"
          onClick={() => setOpen((value) => !value)}
          className="group/section flex w-full cursor-pointer items-center gap-1 px-2 text-left text-label-sm font-medium uppercase tracking-[0.09em] text-sidebar-foreground/55 transition-colors hover:text-sidebar-foreground/85 group-data-[collapsible=icon]:hidden"
          aria-expanded={expanded}
        >
          <span className="truncate">
            {section.i18nKey ? t(section.i18nKey) : section.label}
          </span>
          <ChevronDown
            className={`size-3 shrink-0 opacity-0 transition-all duration-200 group-hover/section:opacity-70 ${
              expanded ? "" : "-rotate-90 opacity-70"
            }`}
          />
        </button>
      ) : null}

      {expanded ? (
        <SidebarMenu className="gap-0.5">
          {section.items.map((group) => (
            <NavGroupItem key={group.href} group={group} isActive={isActive} />
          ))}
        </SidebarMenu>
      ) : null}
    </div>
  )
}

/** The one action that isn't a place. Several things can be created, so it is
 *  a menu rather than a link — and it sits above the nav, never inside it. */
function CreateButton() {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        {/* Left-aligned with the chevron pushed right: that is what makes it
            read as a MENU rather than a link. Centred (the first attempt) it
            looked like a stray CTA dropped into the nav. */}
        {/* Carries the nav's own hover fill as its RESTING state — filled
            enough to read as the one action in a column of links, without a
            near-black slab. It shares that fill with the ACTIVE nav item, and
            that is fine: the active item is told apart by its accent-coloured
            label, not by a different background. Mixing this one toward the
            sidebar to separate them (an earlier attempt) made it nearly
            invisible on dark, where sidebar and accent are 16 points apart. */}
        <Button
          variant="ghost"
          size="sm"
          className="h-8 w-full justify-start gap-2 bg-[color-mix(in_oklch,var(--sidebar-accent),var(--sidebar)_55%)] px-2.5 font-medium text-sidebar-accent-foreground hover:bg-sidebar-accent group-data-[collapsible=icon]:justify-center group-data-[collapsible=icon]:px-0"
        >
          <Plus className="shrink-0" />
          <span className="group-data-[collapsible=icon]:hidden">
            {createMenu.label}
          </span>
          <ChevronDown className="ml-auto opacity-60 group-data-[collapsible=icon]:hidden" />
        </Button>
      </DropdownMenuTrigger>
      <CreateMenuContent />
    </DropdownMenu>
  )
}

function NavGroupItem({
  group,
  isActive,
}: {
  group: NavGroup
  isActive: (href: string) => boolean
}) {
  const t = useTranslations("nav")
  const label = group.i18nKey ? t(group.i18nKey) : group.title
  const active = isActive(group.href)
  const childActive = group.children?.some((child) => isActive(child.href))
  const [open, setOpen] = useState(active || childActive || false)

  if (!group.children) {
    return (
      <SidebarMenuItem>
        <SidebarMenuButton asChild isActive={active} tooltip={label}>
          <Link href={group.href}>
            <group.icon />
            <span>{label}</span>
          </Link>
        </SidebarMenuButton>
      </SidebarMenuItem>
    )
  }

  return (
    <SidebarMenuItem>
      <SidebarMenuButton
        isActive={active || childActive}
        tooltip={label}
        onClick={() => setOpen((state) => !state)}
        className="cursor-pointer"
      >
        <group.icon />
        <span>{label}</span>
        <ChevronRight
          className={`ml-auto size-3.5 transition-transform ${open ? "rotate-90" : ""}`}
        />
      </SidebarMenuButton>
      {open ? (
        <SidebarMenuSub>
          {group.children.map((child) => (
            <SidebarMenuSubItem key={child.href}>
              <SidebarMenuSubButton asChild isActive={isActive(child.href)}>
                <Link href={child.href}>
                  <child.icon />
                  <span>{child.i18nKey ? t(child.i18nKey) : child.title}</span>
                </Link>
              </SidebarMenuSubButton>
            </SidebarMenuSubItem>
          ))}
        </SidebarMenuSub>
      ) : null}
    </SidebarMenuItem>
  )
}

function getInitials(name?: string | null, email?: string | null) {
  const words = name?.trim().split(/\s+/).filter(Boolean) ?? []
  const value =
    words.length >= 2
      ? `${words[0][0]}${words[1][0]}`
      : words[0]?.slice(0, 2) || email?.slice(0, 2) || "U"
  return value.toUpperCase()
}

/**
 * The brand at the top of the rail — and, when the rail is collapsed, the way
 * back out of it.
 *
 * Expanded, it is the logo + name, linking home like a product logo should.
 *
 * Collapsed, the logo is the ONLY thing at that spot and there is no room for a
 * separate expand control, so it becomes that control: hovering swaps the mark
 * for a panel-open glyph and a click expands the rail instead of navigating.
 * The swap is hover-gated and reduced to a plain crossfade — a mark that
 * silently turns into a button on tap would be a trap on touch, so the glyph
 * only appears where a real pointer can hover first.
 */
function BrandHeader() {
  const { state, toggleSidebar } = useSidebar()

  const mark =
    "logo" in appBrand && appBrand.logo ? (
      <img
        src={appBrand.logo as string}
        alt={appBrand.name}
        className="size-8 rounded-lg object-contain"
      />
    ) : (
      <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary/12 text-primary">
        <span className="text-sm font-semibold">
          {appBrand.name.slice(0, 1).toUpperCase()}
        </span>
      </div>
    )

  // Collapsed: the mark IS the expand button.
  if (state === "collapsed") {
    return (
      <SidebarMenuButton
        onClick={toggleSidebar}
        tooltip="Expand sidebar"
        aria-label="Expand sidebar"
        className="group/brand"
      >
        <span className="relative flex size-8 items-center justify-center">
          {/* Resting: the logo. Hover: the maximize glyph fades in over it.
              A tap does the same thing the hover previews — expand — so plain
              group-hover needs no pointer gate to be safe here. */}
          <span className="transition-opacity duration-150 group-hover/brand:opacity-0">
            {mark}
          </span>
          <PanelLeftOpen className="absolute size-4 text-sidebar-foreground opacity-0 transition-opacity duration-150 group-hover/brand:opacity-100" />
        </span>
      </SidebarMenuButton>
    )
  }

  // Expanded: the brand, linking home.
  return (
    <SidebarMenuButton asChild>
      <Link href="/dashboard">
        {mark}
        <div className="grid flex-1 text-left text-sm leading-tight">
          <span className="truncate font-semibold">{appBrand.name}</span>
          {"subtitle" in appBrand && (appBrand as Record<string, string>).subtitle ? (
            <span className="truncate text-xs text-muted-foreground">
              {(appBrand as Record<string, string>).subtitle}
            </span>
          ) : null}
        </div>
      </Link>
    </SidebarMenuButton>
  )
}

export function AppSidebar() {
  const pathname = usePathname()
  const tNav = useTranslations("nav")
  const { data: session } = useSession()
  const displayName = session?.user?.name || session?.user?.email || "User"
  const displayEmail = session?.user?.email || ""
  const accountLabel =
    session?.user?.accountType === "organization" ? "Organization account" : "Personal account"
  const initials = getInitials(session?.user?.name, session?.user?.email)

  const isActive = (href: string) =>
    pathname === href || (href !== "/dashboard" && pathname.startsWith(`${href}/`))

  return (
    <Sidebar collapsible="icon" className="border-r border-sidebar-border">
      {/* h-16 exactly, matching TopNav. It was py-3 around an h-12 button (72px)
          against the topbar's 64px, so the two border-b lines missed each other
          by 8px — which made one continuous chrome surface read as two
          mismatched panels, even though both are bg-sidebar. */}
      <SidebarHeader className="h-16 shrink-0 justify-center border-b border-sidebar-border px-2 py-0">
        <SidebarMenu>
          <SidebarMenuItem>
            <BrandHeader />
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent className="gap-2 px-2 py-3">
        <div className="px-0.5 pb-1">
          <CreateButton />
        </div>
        {navSections.map((section, index) => (
          <NavSectionBlock
            key={section.id}
            section={section}
            isActive={isActive}
            divided={index > 0}
          />
        ))}
        {/* Below the fixed nav, because these are the account's apps rather
            than the product's own screens — and it comes and goes as apps are
            pinned, which a fixed section never should. */}
        <PinnedApps />
      </SidebarContent>

      <SidebarFooter className="border-t border-sidebar-border p-2">
        {/* Help sits directly above the profile — something you reach for
            occasionally and never navigate TO, so it would only dilute the nav.
            Appearance and language deliberately do NOT live here: both are in
            the topbar, and having them in two places meant two controls for one
            setting. */}
        <SidebarMenu className="mb-1 gap-0.5">
          {footerNav.map((item) => {
            const label = item.i18nKey ? tNav(item.i18nKey) : item.title
            return (
              <SidebarMenuItem key={item.href}>
                <SidebarMenuButton asChild isActive={isActive(item.href)} tooltip={label}>
                  <Link href={item.href}>
                    <item.icon />
                    <span>{label}</span>
                  </Link>
                </SidebarMenuButton>
              </SidebarMenuItem>
            )
          })}
        </SidebarMenu>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button
              variant="ghost"
              className="h-auto w-full justify-start rounded-xl px-2 py-2"
            >
              <Avatar>
                <AvatarFallback className="bg-primary text-primary-foreground text-xs font-semibold">
                  {initials}
                </AvatarFallback>
              </Avatar>
              <div className="grid min-w-0 flex-1 text-left leading-tight">
                <span className="truncate text-sm font-medium">{displayName}</span>
                <span className="truncate text-xs text-muted-foreground">
                  {accountLabel}
                </span>
              </div>
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" side="right" className="w-56">
            <DropdownMenuLabel className="flex flex-col">
              <span>{displayName}</span>
              <span className="text-xs font-normal text-muted-foreground">
                {displayEmail}
              </span>
            </DropdownMenuLabel>
            <DropdownMenuSeparator />
            <DropdownMenuItem asChild>
              <Link href="/settings">Settings</Link>
            </DropdownMenuItem>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              variant="destructive"
              onClick={() => signOut({ callbackUrl: "/login" })}
            >
              <LogOut />
              Log out
            </DropdownMenuItem>
          </DropdownMenuContent>
        </DropdownMenu>
      </SidebarFooter>

      <SidebarRail />
    </Sidebar>
  )
}
