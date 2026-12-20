/**
 * App accent colours — ONE table, read by the create form's swatch picker and
 * by every card that renders an app.
 *
 * `accent` is a column on product_app and is stored as the KEY ("violet"), not
 * a hex value: the same key has to resolve to a different shade in light and
 * dark, which a stored hex cannot do.
 *
 * Colour is concentrated in ONE small saturated tile and nowhere else. Two
 * earlier attempts spread it across the card — first a 4px bar along the top
 * (read as a browser tab), then a gradient wash over the body (read as
 * decoration) — and both cheapened the card. Notion, Linear, Jira and Google
 * Workspace all converge on the same answer: a small solid square carries the
 * identity, the card stays neutral.
 */
export type AppAccent = {
  value: string
  /** Filled circle for the picker. */
  swatch: string
  /** Saturated square holding the app's initials — its stand-in logo. */
  solid: string
  /** Tinted square holding the icon. */
  tile: string
  /** A FLAT tinted band behind a hero. Flat, not a gradient-to-transparent:
   *  at the low opacity a hero needs, a fade reads as a rendering artifact
   *  rather than a decision — the band should look filled and end on a rule.
   *
   *  Hero only. At 280px the same tint on a card reads as decoration, which is
   *  why cards carry a solid tile instead. */
  hero: string
}

export const APP_ACCENTS: AppAccent[] = [
  {
    value: "violet",
    swatch: "bg-violet-500",
    solid: "bg-violet-500 text-white dark:bg-violet-500/90",
    tile: "bg-violet-500/12 text-violet-600 dark:text-violet-400",
    hero: "bg-violet-500/[0.07] dark:bg-violet-500/[0.12]",
  },
  {
    value: "blue",
    swatch: "bg-blue-500",
    solid: "bg-blue-500 text-white dark:bg-blue-500/90",
    tile: "bg-blue-500/12 text-blue-600 dark:text-blue-400",
    hero: "bg-blue-500/[0.07] dark:bg-blue-500/[0.12]",
  },
  {
    value: "emerald",
    swatch: "bg-emerald-500",
    solid: "bg-emerald-500 text-white dark:bg-emerald-500/90",
    tile: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400",
    hero: "bg-emerald-500/[0.07] dark:bg-emerald-500/[0.12]",
  },
  {
    value: "amber",
    swatch: "bg-amber-500",
    solid: "bg-amber-500 text-white dark:bg-amber-500/90",
    tile: "bg-amber-500/12 text-amber-600 dark:text-amber-400",
    hero: "bg-amber-500/[0.07] dark:bg-amber-500/[0.12]",
  },
  {
    value: "rose",
    swatch: "bg-rose-500",
    solid: "bg-rose-500 text-white dark:bg-rose-500/90",
    tile: "bg-rose-500/12 text-rose-600 dark:text-rose-400",
    hero: "bg-rose-500/[0.07] dark:bg-rose-500/[0.12]",
  },
  {
    value: "teal",
    swatch: "bg-teal-500",
    solid: "bg-teal-500 text-white dark:bg-teal-500/90",
    tile: "bg-teal-500/12 text-teal-600 dark:text-teal-400",
    hero: "bg-teal-500/[0.07] dark:bg-teal-500/[0.12]",
  },
]

/**
 * The app's stored accent, or a deterministic one derived from its id.
 *
 * Every app created before the picker existed has `accent = NULL`, and a row
 * of identical grey cards is the thing the accent exists to prevent. Hashed
 * off the id rather than the list index so a card keeps its colour when the
 * list is filtered or reordered.
 */
export function appAccent(app: { id: string; accent?: string | null }): AppAccent {
  const stored = APP_ACCENTS.find((entry) => entry.value === app.accent)
  if (stored) return stored
  let hash = 0
  for (let i = 0; i < app.id.length; i += 1) {
    hash = (hash * 31 + app.id.charCodeAt(i)) >>> 0
  }
  return APP_ACCENTS[hash % APP_ACCENTS.length]
}

/**
 * The app's stand-in logo: up to two initials. A generic glyph repeated on
 * every card carries no identity — "IO" and "GD" are legible at 36px and
 * survive being colour-blind, which the accent alone does not.
 */
export function appInitials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean)
  if (words.length === 0) return "?"
  if (words.length === 1) return words[0].slice(0, 2).toUpperCase()
  return (words[0][0] + words[1][0]).toUpperCase()
}
