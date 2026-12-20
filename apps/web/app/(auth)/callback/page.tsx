"use client"

/**
 * OAuth callback page — /auth/callback
 *
 * Flow:
 *  1. Provider (Google etc.) redirects here with ?code=xxx&state=yyy
 *  2. We read the provider from sessionStorage (set before the redirect in oauth-start)
 *  3. Sign in via Auth.js CredentialsProvider mode=oauth-callback
 *  4. Auth.js forwards code + state to the backend and stores the returned TokenPair
 *  5. Redirect to /dashboard (or /signup if is_new_user)
 */

import { Suspense, useEffect, useState } from "react"
import { useRouter, useSearchParams } from "next/navigation"
import { getSession, signIn } from "next-auth/react"
import { Loader2 } from "lucide-react"

function safeCallbackUrl(callbackUrl?: string | null) {
  if (!callbackUrl) return "/dashboard"
  if (!callbackUrl.startsWith("/") || callbackUrl.startsWith("//")) return "/dashboard"
  if (callbackUrl.startsWith("/login") || callbackUrl.startsWith("/signup")) return "/dashboard"
  return callbackUrl
}

function CallbackContent() {
  const router = useRouter()
  const params = useSearchParams()
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const code = params.get("code")
    const state = params.get("state")
    const errorParam = params.get("error")

    if (errorParam) {
      setError(`Sign-in was cancelled or failed: ${errorParam}`)
      return
    }

    if (!code || !state) {
      setError("Missing code or state parameter.")
      return
    }

    const provider = sessionStorage.getItem("oauth_provider") ?? "google"

    async function exchange() {
      try {
        const result = await signIn("credentials", {
          mode: "oauth-callback",
          provider,
          code,
          state,
          redirect: false,
        })

        if (result?.error) {
          setError("Sign-in failed after OAuth. Please try again.")
          return
        }

        sessionStorage.removeItem("oauth_provider")
        const callbackUrl = safeCallbackUrl(sessionStorage.getItem("oauth_callback_url"))
        sessionStorage.removeItem("oauth_callback_url")
        const session = await getSession()
        router.push(session?.isNewUser ? "/signup?onboarding=1" : callbackUrl)
      } catch (err) {
        const msg = err instanceof Error ? err.message : "OAuth callback failed"
        setError(msg)
      }
    }

    exchange()
  }, [params, router])

  if (error) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-4 p-8">
        <p className="text-center text-sm text-destructive">{error}</p>
        <a href="/login" className="text-sm underline underline-offset-4">
          Back to login
        </a>
      </div>
    )
  }

  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3">
      <Loader2 className="size-6 animate-spin text-muted-foreground" />
      <p className="text-sm text-muted-foreground">Completing sign-in…</p>
    </div>
  )
}

export default function OAuthCallbackPage() {
  return (
    <Suspense
      fallback={
        <div className="flex flex-1 flex-col items-center justify-center gap-3">
          <Loader2 className="size-6 animate-spin text-muted-foreground" />
          <p className="text-sm text-muted-foreground">Loading…</p>
        </div>
      }
    >
      <CallbackContent />
    </Suspense>
  )
}
