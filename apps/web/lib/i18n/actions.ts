"use server"

import { cookies } from "next/headers"

import { LOCALE_COOKIE, type Locale } from "./config"

/** Persist the user's language choice (cookie). Pair with router.refresh(). */
export async function setLocale(locale: Locale): Promise<void> {
  const store = await cookies()
  store.set(LOCALE_COOKIE, locale, {
    path: "/",
    maxAge: 60 * 60 * 24 * 365,
    sameSite: "lax",
  })
}
