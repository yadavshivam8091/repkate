/** Supported locales. India-first; add ta/te/bn/mr/gu/kn/ml/pa/or by dropping a
 *  messages/<locale>.json and extending this list — no code changes needed. */
export const locales = ["en", "hi"] as const

export type Locale = (typeof locales)[number]

export const defaultLocale: Locale = "en"

/** Native display names for the language switcher. */
export const localeNames: Record<Locale, string> = {
  en: "English",
  hi: "हिन्दी",
}

export const LOCALE_COOKIE = "locale"

export function isLocale(value: string | undefined | null): value is Locale {
  return value != null && (locales as readonly string[]).includes(value)
}
