import { NextResponse } from "next/server"

import { auth } from "@/lib/auth"

const publicRoutes = new Set(["/login", "/signup", "/forgot-password", "/callback", "/invitations/accept"])

/**
 * DEV-ONLY auth bypass: when the backend is down you can't log in, so set
 * NEXT_PUBLIC_BYPASS_AUTH=true in .env.local to preview the UI without a session.
 * Hard-guarded to non-production so it can never ship live.
 */
const bypassAuth =
  process.env.NEXT_PUBLIC_BYPASS_AUTH === "true" && process.env.NODE_ENV !== "production"

/** Hostname prefix that serves the workflow-app surface. When a request
 *  arrives on `workflowapp.<domain>`, `/{slug}/*` is rewritten onto the
 *  internal `/workflowapp/{slug}/*` mount. Per-slug subdomains later only
 *  change how the slug is extracted here. */
const APP_HOST_PREFIX = "workflowapp."

/** Login lives on the platform origin, never on the app subdomain. */
const PLATFORM_ORIGIN = process.env.NEXT_PUBLIC_PLATFORM_ORIGIN ?? ""

function loginRedirect(requestUrl: URL): NextResponse {
  const origin = PLATFORM_ORIGIN || requestUrl.origin
  const loginUrl = new URL("/login", origin)
  loginUrl.searchParams.set("callbackUrl", requestUrl.toString())
  return NextResponse.redirect(loginUrl)
}

export default auth((request) => {
  if (bypassAuth) return NextResponse.next()

  const { nextUrl } = request
  const host = request.headers.get("host") ?? ""
  const isAppHost = host.startsWith(APP_HOST_PREFIX)
  const isPublicRoute = !isAppHost && publicRoutes.has(nextUrl.pathname)

  if (!request.auth && !isPublicRoute) {
    return loginRedirect(nextUrl)
  }
  if (request.auth?.error === "RefreshTokenExpired" && !isPublicRoute) {
    return loginRedirect(nextUrl)
  }

  // The app subdomain serves ONLY apps: workflowapp.X/{slug} → /workflowapp/{slug}.
  if (isAppHost) {
    if (nextUrl.pathname.startsWith("/workflowapp/") || nextUrl.pathname === "/workflowapp") {
      return NextResponse.next()
    }
    const rewritten = nextUrl.clone()
    rewritten.pathname = `/workflowapp${nextUrl.pathname}`
    return NextResponse.rewrite(rewritten)
  }

  // /ops is for internal Repkate operators only — any active platform role.
  if (nextUrl.pathname.startsWith("/ops") && !request.auth?.user.platformRole) {
    return NextResponse.redirect(new URL("/dashboard", nextUrl.origin))
  }

  return NextResponse.next()
})

export const config = {
  matcher: ["/((?!api|_next/static|_next/image|favicon.ico|.*\\..*).*)"],
}
