"use client"

import { useTransition } from "react"
import { useLocale, useTranslations } from "next-intl"
import { useRouter } from "next/navigation"
import { Check, Languages } from "lucide-react"

import { locales, localeNames, type Locale } from "@/lib/i18n/config"
import { setLocale } from "@/lib/i18n/actions"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

export function LocaleSwitcher() {
  const current = useLocale() as Locale
  const t = useTranslations("common")
  const router = useRouter()
  const [pending, startTransition] = useTransition()

  const change = (locale: Locale) =>
    startTransition(async () => {
      await setLocale(locale)
      router.refresh()
    })

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        {/* Topbar shape, matching ThemeToggle beside it: ghost icon button,
            round, muted. It used to be a full-width sidebar row — the current
            language now reads from the checkmark in the menu. */}
        <Button
          variant="ghost"
          size="icon"
          disabled={pending}
          className="rounded-full text-muted-foreground"
          aria-label={t("language")}
        >
          <Languages className="shrink-0" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-44">
        <DropdownMenuLabel>{t("language")}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {locales.map((locale) => (
          <DropdownMenuItem key={locale} onClick={() => change(locale)}>
            <span className="flex-1">{localeNames[locale]}</span>
            {locale === current ? <Check className="size-4 text-primary" /> : null}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
