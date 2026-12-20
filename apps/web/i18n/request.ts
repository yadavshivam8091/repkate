import { getRequestConfig } from "next-intl/server"
import { cookies } from "next/headers"

import { defaultLocale, isLocale } from "@/lib/i18n/config"

/**
 * Cookie/profile-based locale (no URL routing). Reads the `locale` cookie set by the
 * language switcher; falls back to the default. Loads the matching message catalog.
 */
export default getRequestConfig(async () => {
  const cookieLocale = (await cookies()).get("locale")?.value
  const locale = isLocale(cookieLocale) ? cookieLocale : defaultLocale

  return {
    locale,
    messages: (await import(`../messages/${locale}.json`)).default,
  }
})
