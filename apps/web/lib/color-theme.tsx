"use client"

import * as React from "react"

/**
 * The COLOUR THEME axis — independent of light/dark.
 *
 * Two settings, two axes:
 *   • Appearance (topbar)  → light | dark | system   ← next-themes, `class`
 *   • Theme (Settings)     → neutral | teal | …      ← this file, `data-theme`
 *
 * They compose in CSS: `[data-theme="teal"]` is teal-light and
 * `[data-theme="teal"].dark` is teal-dark (see app/globals.css).
 *
 * Why not next-themes for both: its ThemeProvider short-circuits when it finds
 * an existing ThemeContext —
 *   `useContext(ThemeContext) ? <>{children}</> : <Theme …/>`
 * — so a second, nested provider renders nothing at all. One axis is all it
 * can do, which is why this axis is hand-rolled rather than configured.
 */

export const COLOR_THEMES = [
  {
    id: "neutral",
    label: "Gray & White",
    description: "Quiet neutrals, colour only where it means something",
    // Swatch order: page · card · accent. Purely for the picker preview.
    swatch: ["#f5f5f5", "#fdfdfd", "#262626"],
  },
  {
    id: "teal",
    label: "Teal",
    description: "RepKate's original brand palette",
    swatch: ["#f1f4f3", "#ffffff", "#005c55"],
  },
  {
    id: "purple",
    label: "Purple",
    description: "Violet accents over faintly warm greys",
    swatch: ["#f7f6fa", "#fdfdfe", "#7c3aed"],
  },
] as const

export type ColorTheme = (typeof COLOR_THEMES)[number]["id"]

const DEFAULT_COLOR_THEME: ColorTheme = "neutral"
const COLOR_THEME_STORAGE_KEY = "repkate-color-theme"

function isColorTheme(value: string | null): value is ColorTheme {
  return !!value && COLOR_THEMES.some((theme) => theme.id === value)
}

/** Neutral lives on bare `:root`, so it is the ABSENCE of the attribute —
 *  which keeps the default path free of any attribute juggling. */
function applyColorTheme(theme: ColorTheme) {
  const root = document.documentElement
  if (theme === DEFAULT_COLOR_THEME) root.removeAttribute("data-theme")
  else root.setAttribute("data-theme", theme)
}

type ColorThemeContextValue = {
  colorTheme: ColorTheme
  setColorTheme: (theme: ColorTheme) => void
}

const ColorThemeContext = React.createContext<ColorThemeContextValue>({
  colorTheme: DEFAULT_COLOR_THEME,
  setColorTheme: () => {},
})

export function ColorThemeProvider({ children }: { children: React.ReactNode }) {
  const [colorTheme, setState] = React.useState<ColorTheme>(DEFAULT_COLOR_THEME)

  // Read AFTER mount: localStorage does not exist on the server, and the
  // blocking script in app/layout.tsx has already painted the right colours,
  // so this only syncs React's copy of the truth.
  React.useEffect(() => {
    const stored = window.localStorage.getItem(COLOR_THEME_STORAGE_KEY)
    if (isColorTheme(stored)) setState(stored)
  }, [])

  const setColorTheme = React.useCallback((theme: ColorTheme) => {
    setState(theme)
    applyColorTheme(theme)
    try {
      window.localStorage.setItem(COLOR_THEME_STORAGE_KEY, theme)
    } catch {
      // Private mode / storage disabled: the choice still applies for this
      // session, it just will not be remembered. Not worth failing over.
    }
  }, [])

  const value = React.useMemo(
    () => ({ colorTheme, setColorTheme }),
    [colorTheme, setColorTheme]
  )

  return (
    <ColorThemeContext.Provider value={value}>{children}</ColorThemeContext.Provider>
  )
}

export function useColorTheme() {
  return React.useContext(ColorThemeContext)
}

/**
 * Runs before first paint, so a teal user never sees a neutral flash. Mirrors
 * next-themes' own approach; kept deliberately tiny and failure-tolerant,
 * because a throw here would block the whole document.
 */
export const COLOR_THEME_SCRIPT = `(function(){try{var t=localStorage.getItem(${JSON.stringify(
  COLOR_THEME_STORAGE_KEY
)});if(t&&t!==${JSON.stringify(
  DEFAULT_COLOR_THEME
)})document.documentElement.setAttribute("data-theme",t)}catch(e){}})()`
