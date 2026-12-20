"use client"

import { Suspense, useEffect, useRef, useState } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import { Loader2 } from "lucide-react"

import { Button } from "@/components/ui/button"
import { completeConnection } from "@/lib/sdk"
import { useConnectionAccount } from "@/features/integrations/use-connection-account"
import { takeReturn } from "@/features/apps/create/draft"

function ConnectionCallbackContent() {
  const router = useRouter()
  const params = useSearchParams()
  const accountQuery = useConnectionAccount()
  const started = useRef(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (started.current || accountQuery.isLoading) return
    const providerError = params.get("error")
    const code = params.get("code") ?? params.get("oauth_code")
    const state = params.get("state") ?? params.get("oauth_state")
    if (providerError || !code || !state || !accountQuery.data) {
      setError(providerError ? `Authorization failed: ${providerError}` : "Missing OAuth callback details.")
      return
    }
    const connector = sessionStorage.getItem(`repkate.oauth-connector:${state}`)
    const provider = sessionStorage.getItem(`repkate.oauth-provider:${state}`)
    if (!connector) {
      setError("This authorization session has expired. Start the connection again.")
      return
    }

    started.current = true
    void completeConnection(accountQuery.data, connector, { code, state })
      .then(() => {
        sessionStorage.removeItem(`repkate.oauth-connector:${state}`)
        sessionStorage.removeItem(`repkate.oauth-provider:${state}`)
        // A connection started somewhere else comes back there. Without this,
        // connecting an account midway through creating an app dropped you on
        // the integrations page with four steps of unsaved work behind you.
        const query = `oauth_success=1&connector=${encodeURIComponent(connector)}&provider=${encodeURIComponent(provider ?? connector)}`
        const returnTo = takeReturn()
        router.replace(
          returnTo
            ? `${returnTo}${returnTo.includes("?") ? "&" : "?"}${query}`
            : `/integrations?${query}`,
        )
      })
      .catch((callbackError: unknown) => {
        setError(callbackError instanceof Error ? callbackError.message : "Could not complete the connection.")
      })
  }, [accountQuery.data, accountQuery.isLoading, params, router])

  if (error || accountQuery.isError) {
    return (
      <div className="flex min-h-64 flex-col items-center justify-center gap-3 p-8 text-center">
        <p className="text-sm text-destructive">{error ?? "Could not load your account."}</p>
        <Button variant="outline" onClick={() => router.replace("/integrations")}>Back to integrations</Button>
      </div>
    )
  }

  return (
    <div className="flex min-h-64 flex-col items-center justify-center gap-3 p-8">
      <Loader2 className="size-6 animate-spin text-primary" />
      <p className="text-sm text-on-surface-variant">Completing your connection…</p>
    </div>
  )
}

export default function ConnectionCallbackPage() {
  return <Suspense fallback={<div className="flex min-h-64 items-center justify-center"><Loader2 className="size-6 animate-spin text-primary" /></div>}><ConnectionCallbackContent /></Suspense>
}
