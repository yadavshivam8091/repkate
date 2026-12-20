"use client"

import Link from "next/link"
import { Check, Star } from "lucide-react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { Providers } from "@/features/apps/create/sources"

/**
 * ONE card for the whole library.
 *
 * A workflow template and a published app are different things, but the
 * questions people ask of them are the same, in the same order: what is it,
 * how big is it, what does it touch, has anyone used it, and what happens if I
 * click. So they get one card and one layout, and only the words differ.
 *
 * Before this the two shelves looked like two products — the apps card was a
 * neutral panel with a small solid tile and square chips; the template card was
 * a 160px colour band with a cycling palette, rounded-full uppercase badges and
 * a backdrop blur. Side by side under one set of tabs, that read as a bug.
 *
 * Every region has a RESERVED height because the cards sit in a grid: one item
 * with a description and two bullets beside one with neither used to end its
 * footer 40px higher, and a row of misaligned buttons reads as broken rather
 * than as varied.
 */
export type LibraryCardProps = {
  /** The tile: an app's glyph, or a category icon for a template. */
  tile: React.ReactNode
  name: string
  /** "operations · 2 parts · 12 steps" — category first, then size. */
  meta: string
  description: string
  /** What you get: an app's parts, a template's steps. Two, then "+N more". */
  bullets?: string[]
  /** Connector slugs. `No connectors needed` when empty, never a blank gap. */
  providers: string[]
  featured?: boolean
  /** Already yours — "Installed here" on an app, "3 in your account" on a
   *  template. Sits by the buttons because it qualifies the action. */
  owned?: string | null
  /** The social-proof line under the rule. */
  footnote: string
  /** Where the whole card goes: the safe act, always. */
  href?: string
  onOpen?: () => void
  /** The safe button (View / Preview) and the committing one (Install / Use). */
  secondary: { label: string; href?: string; onClick?: () => void }
  primary: { label: string; href?: string; onClick?: () => void; icon?: React.ReactNode }
  busy?: boolean
}

export function LibraryCard({
  tile,
  name,
  meta,
  description,
  bullets = [],
  providers,
  featured,
  owned,
  footnote,
  href,
  onOpen,
  secondary,
  primary,
  busy,
}: LibraryCardProps) {
  const shown = bullets.slice(0, 2)

  const body = (
    <>
      <div className="flex items-start gap-2.5">
        {tile}
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-sm font-medium text-on-surface">{name}</span>
          {/* Category as plain meta, not a chip: the chip row in the toolbar
              already labels the shelf, and every card repeating a chip turns a
              filter into wallpaper. */}
          <span className="truncate text-xs capitalize text-on-surface-variant">{meta}</span>
        </span>
        {featured ? (
          <span className="flex shrink-0 items-center gap-1 rounded-md bg-primary/12 px-1.5 py-0.5 text-[10px] font-medium text-primary">
            <Star className="size-2.5" />
            Featured
          </span>
        ) : null}
      </div>

      <p className="line-clamp-2 min-h-8 text-xs leading-4 text-on-surface-variant">
        {description}
      </p>

      {/* 52px, not 36: two bullets AND the overflow line. Reserving only the
          bullets meant a card with "+2 more" stood 14px taller than its
          neighbour, so a row of footers stepped down like a staircase. */}
      <ul className="flex min-h-[3.25rem] flex-col gap-0.5">
        {shown.map((line) => (
          <li key={line} className="flex items-center gap-1.5 text-xs text-on-surface-variant">
            <span className="size-1 shrink-0 rounded-full bg-outline" />
            <span className="truncate">{line}</span>
          </li>
        ))}
        {bullets.length > shown.length ? (
          <li className="pl-2.5 text-[11px] text-on-surface-variant/70">
            +{bullets.length - shown.length} more
          </li>
        ) : null}
      </ul>

      {/* Logos need no "Works with" label — a row of service marks says it. */}
      <span className="mt-auto flex min-h-6 items-center gap-2">
        {providers.length > 0 ? (
          <Providers providers={providers} max={5} size={6} />
        ) : (
          <span className="text-[11px] text-on-surface-variant/70">No connectors needed</span>
        )}
      </span>
    </>
  )

  return (
    <div
      className={cn(
        "card-raised card-raised-hover group flex flex-col rounded-xl border bg-card",
        // The border takes the THEME's accent on hover, not a hardcoded ink:
        // `primary` is near-black in the default theme and teal under
        // `[data-theme="teal"]`, so the highlight is the user's colour rather
        // than ours. The lift alone was ambiguous — a 1px shadow change is hard
        // to attribute to the card you are pointing at when six sit in a row.
        "border-outline-variant transition-colors duration-150 hover:border-primary",
        // Keyboard parity: tabbing to the card's link marks the same card the
        // mouse would, or the hover state is a mouse-only feature.
        "focus-within:border-primary",
      )}
    >
      {href ? (
        <Link href={href} className="flex flex-1 flex-col gap-2.5 p-3.5">
          {body}
        </Link>
      ) : (
        <button
          type="button"
          onClick={onOpen}
          className="flex flex-1 flex-col gap-2.5 p-3.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-primary"
        >
          {body}
        </button>
      )}

      <div className="flex items-center gap-2 border-t border-outline-variant/70 px-3.5 py-2.5">
        <span className="flex min-w-0 flex-1 flex-col">
          {owned ? (
            <span className="flex items-center gap-1 text-[11px] font-medium text-emerald-600 dark:text-emerald-400">
              <Check className="size-3" />
              {owned}
            </span>
          ) : null}
          <span className="truncate text-[11px] text-on-surface-variant">{footnote}</span>
        </span>
        <CardAction {...secondary} variant="outline" />
        {/* The committing action is always SOLID — Install on an app, Use on a
            template — and takes its colour from the theme's `primary`, which is
            near-black in the default theme, teal under `[data-theme="teal"]`, and
            the light accent in dark mode. Pinning it to `on-surface` made it
            near-black in every theme, which is not "dark", it is "ignores your
            theme".

            It also used to go outline whenever you already owned the thing,
            which meant three of four cards on the apps shelf rendered their only
            real affordance as a pale outline and read as disabled. That nuance
            belongs in the WORDS ("Install again"), not in the colour. */}
        <CardAction {...primary} variant="default" busy={busy} />
      </div>
    </div>
  )
}

function CardAction({
  label,
  href,
  onClick,
  icon,
  variant,
  busy,
}: {
  label: string
  href?: string
  onClick?: () => void
  icon?: React.ReactNode
  variant: "outline" | "default"
  busy?: boolean
}) {
  if (href) {
    return (
      <Button asChild size="sm" variant={variant}>
        <Link href={href}>
          {label}
          {icon}
        </Link>
      </Button>
    )
  }
  return (
    <Button size="sm" variant={variant} onClick={onClick} disabled={busy}>
      {label}
      {icon}
    </Button>
  )
}
