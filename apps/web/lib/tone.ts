/**
 * Tone palette — the ONE place icon-chip/text tint combos live.
 *
 * Domain meta maps (activity types, health states, notification kinds) should
 * shrink to `type → { icon, tone }` and resolve visuals through these records,
 * so the palette can never drift between features again.
 */

export type Tone = "brand" | "neutral" | "success" | "warning" | "error"

/** Icon-chip backgrounds (dashboard tile style — bg only, no border). */
export const TONE_CHIP: Record<Tone, string> = {
  brand: "bg-primary/10 text-primary",
  neutral: "bg-surface-container-high text-on-surface-variant",
  success: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400",
  warning: "bg-amber-500/10 text-amber-600 dark:text-amber-400",
  error: "bg-rose-500/10 text-rose-600 dark:text-rose-400",
}

/** Bare background variant (when the icon carries its own text tone). */
export const TONE_BG: Record<Tone, string> = {
  brand: "bg-primary/10",
  neutral: "bg-surface-container-high",
  success: "bg-emerald-500/10",
  warning: "bg-amber-500/10",
  error: "bg-rose-500/10",
}

/** Text tints. */
export const TONE_TEXT: Record<Tone, string> = {
  brand: "text-primary",
  neutral: "text-on-surface-variant",
  success: "text-emerald-600 dark:text-emerald-400",
  warning: "text-amber-600 dark:text-amber-400",
  error: "text-rose-600 dark:text-rose-400",
}
