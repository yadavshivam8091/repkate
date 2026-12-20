"use client"

import * as React from "react"
import { ThemeProvider as NextThemesProvider } from "next-themes"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { SessionProvider, useSession } from "next-auth/react"

import { TooltipProvider } from "@/components/ui/tooltip"
import { setClientAuthState } from "@/lib/auth-client-store"
import { ColorThemeProvider } from "@/lib/color-theme"

/**
 * App-wide client providers: theme (next-themes), data fetching (TanStack
 * Query), and tooltip context. Mounted once in the root layout.
 */
export function RootProviders({ children }: { children: React.ReactNode }) {
  return (
    // Two independent axes. next-themes owns light/dark only — nesting a
    // second one is a no-op by its own design — so the colour palette gets
    // its own provider on `data-theme`. See lib/color-theme.tsx.
    <NextThemesProvider
      attribute="class"
      defaultTheme="system"
      enableSystem
      disableTransitionOnChange
    >
      <ColorThemeProvider>{children}</ColorThemeProvider>
    </NextThemesProvider>
  )
}

export function AppProviders({ children }: { children: React.ReactNode }) {
  const [queryClient] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 60_000,
            refetchOnWindowFocus: false,
          },
        },
      })
  )

  return (
    <SessionProvider
      // NextAuth refetches /api/auth/session on EVERY window focus by default,
      // which in practice means a request each time you alt-tab back to the
      // browser — dozens per dev session, for data that has not changed. The
      // session is a JWT carrying its own expiry, and the API client already
      // refreshes the access token on demand (see lib/api/client.ts), so polling
      // on focus buys nothing. React Query is configured the same way below.
      refetchOnWindowFocus={false}
      // No background polling either: nothing here goes stale on a timer.
      refetchInterval={0}
    >
      <AuthSessionBridge />
      <QueryClientProvider client={queryClient}>
        <TooltipProvider delayDuration={200}>{children}</TooltipProvider>
      </QueryClientProvider>
    </SessionProvider>
  )
}

function AuthSessionBridge() {
  const { data: session, status } = useSession()

  React.useEffect(() => {
    if (status === "loading") return
    // No cleanup: once hydrated, it must stay true for the app's life.
    // Logged-out still hydrates (null token) so callers get a clean 401.
    setClientAuthState(session?.accessToken, session?.expiresAt, true)
  }, [session?.accessToken, session?.expiresAt, status])

  return null
}
