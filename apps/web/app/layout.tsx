import type { Metadata } from "next"
import { Inter } from "next/font/google"
import { NextIntlClientProvider } from "next-intl"

import { ReticleDev } from "./reticle-dev"
import { getLocale, getMessages } from "next-intl/server"

import "./globals.css"
import { RootProviders } from "@/components/providers"
import { Toaster } from "@/components/ui/sonner"
import { COLOR_THEME_SCRIPT } from "@/lib/color-theme"

/**
 * Inter, actually loaded. The stylesheet has named "Inter" as the first family
 * since the beginning, but nothing ever fetched it — so it silently fell back
 * to SF Pro on Macs and to whatever system-ui resolved to everywhere else.
 * That is why the same screen looked different per machine.
 *
 * `variable` feeds --font-inter into the stack in globals.css; `display: swap`
 * keeps text visible during the fetch instead of blanking it.
 */
const inter = Inter({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-inter",
})

export const metadata: Metadata = {
  title: "RepKate",
  description:
    "User-facing web platform for workflow automation, runtime monitoring, and output review.",
  icons: {
    icon: [
      { url: "/favicon/favicon-16x16.png", sizes: "16x16", type: "image/png" },
      { url: "/favicon/favicon-32x32.png", sizes: "32x32", type: "image/png" },
    ],
    apple: [
      { url: "/favicon/apple-touch-icon.png" },
    ],
  },
}

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode
}>) {
  const locale = await getLocale()
  const messages = await getMessages()

  return (
    <html lang={locale} className={inter.variable} suppressHydrationWarning>
      <head>
        {/* Before first paint, so a non-default palette never flashes neutral
            first. next-themes injects its own equivalent for light/dark. */}
        <script dangerouslySetInnerHTML={{ __html: COLOR_THEME_SCRIPT }} />
      </head>
      <body className="antialiased">
        {/* Dev-only: connects the running app to Reticle so an agent can drive it
            and read what is actually on screen. Tree-shaken out of a production
            build by the NODE_ENV check. */}
        {process.env.NODE_ENV === "development" ? <ReticleDev /> : null}
        <NextIntlClientProvider locale={locale} messages={messages}>
          <RootProviders>
            {children}
            <Toaster />
          </RootProviders>
        </NextIntlClientProvider>
      </body>
    </html>
  )
}
