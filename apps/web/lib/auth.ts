/**
 * NextAuth v5 — frontend session manager. All auth logic is delegated to the
 * RepKate backend API (password/OAuth/JWT).
 */

import NextAuth, { type DefaultSession } from "next-auth"
import Credentials from "next-auth/providers/credentials"
import { authSecret } from "@/lib/auth-secret"
import { authApi, type CompanySize, type RegisterRequest } from "@/lib/api-client"

// ─── Session type augmentation ────────────────────────────────────────────────

declare module "next-auth" {
  interface Session {
    user: DefaultSession["user"] & {
      id: string
      accountType?: "individual" | "organization"
      //: Internal Repkate operator role — null for every ordinary customer.
      platformRole?: string | null
    }
    accessToken: string
    expiresAt: number
    isNewUser?: boolean
    error?: "RefreshTokenExpired"
  }
}

// ─── Internal JWT shape (not exported — used only in callbacks) ───────────────

interface AppJWT {
  accessToken: string
  refreshToken: string
  expiresAt: number
  userId: string
  email: string
  accountType?: "individual" | "organization"
  platformRole?: string | null
  isNewUser?: boolean
  error?: "RefreshTokenExpired"
  // NextAuth built-ins
  sub?: string
  name?: string
  picture?: string
  iat?: number
  exp?: number
  jti?: string
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

async function refreshAccessToken(refreshToken: string) {
  try {
    const tokens = await authApi.refresh(refreshToken)
    return {
      accessToken: tokens.access_token,
      refreshToken: tokens.refresh_token,
      expiresAt: Date.now() + tokens.expires_in * 1000,
      error: undefined as undefined,
    }
  } catch {
    return { error: "RefreshTokenExpired" as const }
  }
}

// ─── NextAuth config ──────────────────────────────────────────────────────────

export const { handlers, signIn, signOut, auth } = NextAuth({
  providers: [
    Credentials({
      credentials: {
        mode: { type: "text" },
        email: { type: "email" },
        password: { type: "password" },
        account_type: { type: "text" },
        provider: { type: "text" },
        code: { type: "text" },
        state: { type: "text" },
        invitation_token: { type: "text" },
        phone: { type: "text" },
        country: { type: "text" },
        terms_accepted: { type: "text" },
        first_name: { type: "text" },
        last_name: { type: "text" },
        company_name: { type: "text" },
        company_size: { type: "text" },
        gst_number: { type: "text" },
        email_verification_token: { type: "text" },
        access_token: { type: "text" },
        refresh_token: { type: "text" },
        expires_in: { type: "text" },
      },
      async authorize(credentials) {
        if (!credentials) return null

        // ── Mode 2: Token exchange (post-OAuth) ──
        if (credentials.access_token && credentials.refresh_token) {
          const expiresIn = Number(credentials.expires_in ?? 900)
          try {
            const me = await authApi.me(credentials.access_token as string)
            return {
              id: me.id,
              email: me.email,
              name: me.profile.first_name
                ? `${me.profile.first_name} ${me.profile.last_name ?? ""}`.trim()
                : me.email,
              // These extra fields are picked up in the jwt callback
              accessToken: credentials.access_token as string,
              refreshToken: credentials.refresh_token as string,
              expiresAt: Date.now() + expiresIn * 1000,
              accountType: me.account.account_type,
              platformRole: me.platform_role,
            }
          } catch {
            return null
          }
        }

        // ── Mode 3: OAuth callback ──
        if (credentials.mode === "oauth-callback") {
          if (!credentials.provider || !credentials.code || !credentials.state) {
            return null
          }

          try {
            const tokens = await authApi.oauthCallback(
              credentials.provider as string,
              credentials.code as string,
              credentials.state as string
            )
            const me = await authApi.me(tokens.access_token)
            return {
              id: me.id,
              email: me.email,
              name: me.profile.first_name
                ? `${me.profile.first_name} ${me.profile.last_name ?? ""}`.trim()
                : me.email,
              accessToken: tokens.access_token,
              refreshToken: tokens.refresh_token,
              expiresAt: Date.now() + tokens.expires_in * 1000,
              accountType: me.account.account_type,
              platformRole: me.platform_role,
              isNewUser: tokens.is_new_user,
            }
          } catch {
            return null
          }
        }

        // ── Mode 4: Invitation acceptance ──
        if (credentials.mode === "accept-invitation") {
          if (
            !credentials.invitation_token ||
            !credentials.first_name ||
            !credentials.last_name ||
            !credentials.password
          ) {
            return null
          }

          try {
            const tokens = await authApi.acceptInvitation({
              token: credentials.invitation_token as string,
              first_name: credentials.first_name as string,
              last_name: credentials.last_name as string,
              password: credentials.password as string,
            })
            const me = await authApi.me(tokens.access_token)
            return {
              id: me.id,
              email: me.email,
              name: me.profile.first_name
                ? `${me.profile.first_name} ${me.profile.last_name ?? ""}`.trim()
                : me.email,
              accessToken: tokens.access_token,
              refreshToken: tokens.refresh_token,
              expiresAt: Date.now() + tokens.expires_in * 1000,
              accountType: me.account.account_type,
              platformRole: me.platform_role,
              isNewUser: tokens.is_new_user,
            }
          } catch {
            return null
          }
        }

        // ── Mode 5: Registration ──
        if (credentials.mode === "register") {
          if (!credentials.email || !credentials.password || !credentials.account_type) {
            return null
          }

          const payload: RegisterRequest = {
            account_type: credentials.account_type as RegisterRequest["account_type"],
            email: credentials.email as string,
            password: credentials.password as string,
            terms_accepted: credentials.terms_accepted === "true",
            email_verification_token:
              (credentials.email_verification_token as string | undefined) || null,
            phone: (credentials.phone as string | undefined) || null,
            country: (credentials.country as string | undefined) || "IN",
            first_name: (credentials.first_name as string | undefined) || null,
            last_name: (credentials.last_name as string | undefined) || null,
            company_name: (credentials.company_name as string | undefined) || null,
            company_size: ((credentials.company_size as string | undefined) ||
              null) as CompanySize | null,
            gst_number: (credentials.gst_number as string | undefined) || null,
          }

          try {
            const tokens = await authApi.register(payload)
            const me = await authApi.me(tokens.access_token)
            return {
              id: me.id,
              email: me.email,
              name: me.profile.first_name
                ? `${me.profile.first_name} ${me.profile.last_name ?? ""}`.trim()
                : me.email,
              accessToken: tokens.access_token,
              refreshToken: tokens.refresh_token,
              expiresAt: Date.now() + tokens.expires_in * 1000,
              accountType: me.account.account_type,
              platformRole: me.platform_role,
              isNewUser: tokens.is_new_user,
            }
          } catch {
            return null
          }
        }

        // ── Mode 1: Email + password ──
        if (!credentials.email || !credentials.password) return null
        try {
          const tokens = await authApi.login(
            credentials.email as string,
            credentials.password as string
          )
          const me = await authApi.me(tokens.access_token)
          return {
            id: me.id,
            email: me.email,
            name: me.profile.first_name
              ? `${me.profile.first_name} ${me.profile.last_name ?? ""}`.trim()
              : me.email,
            accessToken: tokens.access_token,
            refreshToken: tokens.refresh_token,
            expiresAt: Date.now() + tokens.expires_in * 1000,
            accountType: me.account.account_type,
            // Without this, an email+password login carries no platform role, so
            // the /ops guard bounces even a granted super_admin to /dashboard —
            // every other authorize branch already sets it.
            platformRole: me.platform_role,
          }
        } catch {
          return null
        }
      },
    }),
  ],

  pages: {
    signIn: "/login",
    newUser: "/signup",
    error: "/login",
  },

  callbacks: {
    async jwt({ token, user }) {
      const t = token as unknown as AppJWT
      const u = user as unknown as (AppJWT & { id: string }) | undefined

      if (u) {
        t.accessToken = u.accessToken
        t.refreshToken = u.refreshToken
        t.expiresAt = u.expiresAt
        t.userId = u.id ?? ""
        t.email = u.email ?? ""
        t.name = u.name ?? u.email ?? ""
        t.accountType = u.accountType
        t.platformRole = u.platformRole
        t.isNewUser = u.isNewUser
        return token
      }

      if (Date.now() < t.expiresAt - 30_000) return token

      const refreshed = await refreshAccessToken(t.refreshToken)
      if (refreshed.error) {
        t.error = "RefreshTokenExpired"
        return token
      }
      t.accessToken = refreshed.accessToken!
      t.refreshToken = refreshed.refreshToken!
      t.expiresAt = refreshed.expiresAt!
      t.error = undefined
      return token
    },

    async session({ session, token }) {
      const t = token as unknown as AppJWT
      session.accessToken = t.accessToken
      session.expiresAt = t.expiresAt
      session.user.id = t.userId
      session.user.email = t.email
      session.user.name = t.name ?? t.email
      session.user.accountType = t.accountType
      session.user.platformRole = t.platformRole ?? null
      session.isNewUser = t.isNewUser
      if (t.error) session.error = t.error
      return session
    },
  },

  secret: authSecret,
})
