import { appAccent } from "@/lib/app-accent"

/** Each hue as a light and a dark pair — the same key must stay legible on
 *  both grounds, which one stored hex could never do. */
const HUES = {
  teal: { light: ["#0f766e", "#ffffff"], dark: ["#5eead4", "#00302b"] },
  indigo: { light: ["#4f46e5", "#ffffff"], dark: ["#818cf8", "#1e1b4b"] },
  violet: { light: ["#7c3aed", "#ffffff"], dark: ["#a78bfa", "#2e1065"] },
  rose: { light: ["#e11d48", "#ffffff"], dark: ["#fb7185", "#4c0519"] },
  amber: { light: ["#b45309", "#ffffff"], dark: ["#fbbf24", "#451a03"] },
  emerald: { light: ["#047857", "#ffffff"], dark: ["#34d399", "#022c22"] },
  slate: { light: ["#334155", "#ffffff"], dark: ["#94a3b8", "#0f172a"] },
  orange: { light: ["#c2410c", "#ffffff"], dark: ["#fb923c", "#431407"] },
  blue: { light: ["#2563eb", "#ffffff"], dark: ["#60a5fa", "#172554"] },
} as const

export type AccentHue = keyof typeof HUES

/** The stored accent when it is one we know; otherwise the platform's stable
 *  per-id fallback, so a legacy app still differs from its neighbours. */
export function resolveAccent(app: { id: string; accent?: string | null }): AccentHue {
  if (app.accent && app.accent in HUES) return app.accent as AccentHue
  return appAccent(app).value as AccentHue
}

function vars([primary, onPrimary]: readonly [string, string], mix: number): string {
  return (
    `--primary:${primary};--primary-foreground:${onPrimary};--ring:${primary};` +
    `--sidebar-primary:${primary};--sidebar-primary-foreground:${onPrimary};--sidebar-ring:${primary};` +
    `--primary-container:${primary};--on-primary:${onPrimary};--brand:${primary};` +
    `--sidebar-accent:color-mix(in oklch, ${primary} ${mix}%, var(--sidebar));--sidebar-accent-foreground:${primary}`
  )
}

/** Scoped overrides of the platform's accent tokens, light and dark. */
export function accentCss(hue: AccentHue): string {
  const { light, dark } = HUES[hue]
  return (
    `[data-app-accent="${hue}"]{${vars(light, 13)}}` +
    `.dark [data-app-accent="${hue}"]{${vars(dark, 26)}}`
  )
}
