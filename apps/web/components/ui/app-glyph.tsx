"use client"


import { appAccent, appInitials } from "@/lib/app-accent"
import { APP_GLYPHS, APP_GLYPH_PICKER } from "@/lib/app-glyphs"
import { cn } from "@/lib/utils"

/**
 * An app's tile — a chosen glyph, or its initials when it has none. One
 * registry (`lib/app-glyphs`) serves this and the framed app, so a glyph the
 * author picked in the chat draws here too.
 */
const GLYPHS = APP_GLYPHS
const APP_GLYPH_NAMES: readonly string[] = APP_GLYPH_PICKER

const SIZES = {
  /** The sidebar's icon slot — small enough that initials need every pixel. */
  nav: { box: "size-4 rounded text-[8px]", icon: "size-3" },
  sm: { box: "size-8 rounded-lg text-[10px]", icon: "size-4" },
  md: { box: "size-9 rounded-xl text-xs", icon: "size-4.5" },
  lg: { box: "size-12 rounded-2xl text-sm", icon: "size-5.5" },
  xl: { box: "size-14 rounded-2xl text-base", icon: "size-6" },
} as const

export function AppGlyph({
  app,
  size = "md",
  className,
}: {
  /** `id` decides the fallback colour, so a tile is stable before an accent is
   *  chosen and identical on every screen. */
  app: { id: string; name: string; icon?: string | null; accent?: string | null }
  size?: keyof typeof SIZES
  className?: string
}) {
  const accent = appAccent(app)
  const dimensions = SIZES[size]
  const Glyph = app.icon ? GLYPHS[app.icon] : undefined

  return (
    <span
      className={cn(
        "flex shrink-0 items-center justify-center font-semibold tracking-wide transition-colors duration-200",
        dimensions.box,
        app.name.trim() ? accent.solid : "bg-surface-container text-on-surface-variant",
        className,
      )}
    >
      {Glyph ? (
        <Glyph className={dimensions.icon} />
      ) : app.name.trim() ? (
        appInitials(app.name)
      ) : (
        "?"
      )}
    </span>
  )
}

/** The picker. Deliberately small — twelve business glyphs beat a search over
 *  a thousand, and "no glyph" stays a first-class choice. */
export function AppGlyphPicker({
  value,
  onChange,
}: {
  value: string | null
  onChange: (icon: string | null) => void
}) {
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <button
        type="button"
        aria-pressed={value === null}
        onClick={() => onChange(null)}
        className={cn(
          "flex size-8 items-center justify-center rounded-lg border text-[10px] font-semibold transition-colors",
          value === null
            ? "border-on-surface/40 bg-surface-container text-on-surface"
            : "border-outline-variant text-on-surface-variant hover:text-on-surface",
        )}
        title="Use initials"
      >
        Aa
      </button>
      {APP_GLYPH_NAMES.map((name) => {
        const Glyph = GLYPHS[name]
        return (
          <button
            key={name}
            type="button"
            aria-label={name}
            aria-pressed={value === name}
            onClick={() => onChange(name)}
            className={cn(
              "flex size-8 items-center justify-center rounded-lg border transition-colors",
              value === name
                ? "border-on-surface/40 bg-surface-container text-on-surface"
                : "border-outline-variant text-on-surface-variant hover:text-on-surface",
            )}
          >
            <Glyph className="size-4" />
          </button>
        )
      })}
    </div>
  )
}
