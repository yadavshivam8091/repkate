/**
 * GET /api/auth/oauth-start?provider=google
 *
 * Server-side proxy: asks the backend for the OAuth authorization URL,
 * stores the provider in an httpOnly cookie, and returns the URL to the client.
 */

import { NextRequest, NextResponse } from "next/server"
import { authApi } from "@/lib/api-client"

const VALID_PROVIDERS = ["google", "microsoft"] as const
type Provider = (typeof VALID_PROVIDERS)[number]

export async function GET(req: NextRequest) {
  const provider = req.nextUrl.searchParams.get("provider") as Provider | null

  if (!provider || !VALID_PROVIDERS.includes(provider)) {
    return NextResponse.json(
      { error: "Invalid or missing provider. Supported: google, microsoft" },
      { status: 400 }
    )
  }

  try {
    const { authorization_url } = await authApi.getOAuthUrl(provider)

    const res = NextResponse.json({ url: authorization_url })

    // Store provider in a short-lived cookie so the callback page knows
    // which provider to forward the code to.
    res.cookies.set("oauth_provider", provider, {
      httpOnly: true,
      sameSite: "lax",
      maxAge: 600, // 10 minutes — enough for the OAuth dance
      path: "/",
      secure: process.env.NODE_ENV === "production",
    })

    return res
  } catch (err) {
    const message = err instanceof Error ? err.message : "Failed to start OAuth flow"
    return NextResponse.json({ error: message }, { status: 502 })
  }
}
