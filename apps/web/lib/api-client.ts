/**
 * Typed client for the RepKate backend API.
 * All auth routes live under /api/v1/auth (see backend user_router.py).
 */

import { redirectToLoginOnUnauthorized } from "@/lib/api/unauthorized"

const BASE_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000"

// ─── Response types (mirrors backend user_schemas.py) ────────────────────────

export interface TokenPair {
  access_token: string
  refresh_token: string
  token_type: "bearer"
  expires_in: number       // seconds
  is_new_user: boolean
}

/**
 * The account/profile/membership/me shapes come from `lib/api/user-management`,
 * which is the one place they are declared and the one place checked against the
 * live `/auth/me` payload. Type-only imports, so nothing about the client-side
 * fetch layer is pulled into this server-side auth path.
 *
 * They were declared here as well, and the two copies disagreed: this one had
 * `platform_role` and no `permissions`, the other the reverse.
 */
import type {
  AccountOut,
  MembershipOut,
  MeOut,
  UserProfileOut,
} from "@/lib/api/user-management"

export type { AccountOut, MembershipOut, MeOut, UserProfileOut }

export interface OAuthAuthorizeResponse {
  authorization_url: string
  state: string
}

export interface InvitationResolveOut {
  invitation_id: string
  account_id: string
  organization_name: string
  email: string
  role_id: string
  expires_at: string
}

// ─── Request types ────────────────────────────────────────────────────────────

export type CompanySize = "1_10" | "11_50" | "51_200" | "200_plus"

export interface RegisterRequest {
  account_type: "individual" | "organization"
  email: string
  phone?: string | null
  country?: string          // ISO 3166-1 alpha-2, default "IN"
  password: string
  terms_accepted: boolean
  email_verification_token?: string | null
  // Individual fields
  first_name?: string | null
  last_name?: string | null
  // Business fields
  company_name?: string | null
  company_size?: CompanySize | null
  gst_number?: string | null
}

export interface InvitationAcceptRequest {
  token: string
  first_name: string
  last_name: string
  password: string
}

export interface EmailVerificationStartOut {
  verification_token: string
  expires_at: string
  email_delivery_id: string | null
}

export interface EmailVerificationConfirmOut {
  registration_token: string
}

export interface PasswordResetStartOut {
  reset_token: string
  expires_at: string
  email_delivery_id: string | null
}

// ─── HTTP helpers ─────────────────────────────────────────────────────────────

class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string
  ) {
    super(detail)
    this.name = "ApiError"
  }
}

async function request<T>(
  method: "GET" | "POST",
  path: string,
  options: { body?: unknown; accessToken?: string } = {}
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "application/json",
  }
  if (options.accessToken) {
    headers["Authorization"] = `Bearer ${options.accessToken}`
  }

  const res = await fetch(`${BASE_URL}${path}`, {
    method,
    headers,
    body: options.body !== undefined ? JSON.stringify(options.body) : undefined,
    cache: "no-store",
  })

  if (!res.ok) {
    let detail = `${method} ${path} → ${res.status}`
    try {
      const data = await res.json()
      detail = data?.detail ?? data?.message ?? JSON.stringify(data) ?? detail
    } catch {
      // ignore parse error
    }
    if (res.status === 401) redirectToLoginOnUnauthorized()
    throw new ApiError(res.status, detail)
  }

  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

// ─── Auth endpoints ───────────────────────────────────────────────────────────

export const authApi = {
  /** POST /api/v1/auth/register */
  register(data: RegisterRequest): Promise<TokenPair> {
    return request<TokenPair>("POST", "/api/v1/auth/register", { body: data })
  },

  /** POST /api/v1/auth/email-verification/start */
  startEmailVerification(email: string): Promise<EmailVerificationStartOut> {
    return request<EmailVerificationStartOut>(
      "POST",
      "/api/v1/auth/email-verification/start",
      { body: { email } }
    )
  },

  /** POST /api/v1/auth/email-verification/confirm */
  confirmEmailVerification(data: {
    email: string
    code: string
    verification_token: string
  }): Promise<EmailVerificationConfirmOut> {
    return request<EmailVerificationConfirmOut>(
      "POST",
      "/api/v1/auth/email-verification/confirm",
      { body: data }
    )
  },

  /** POST /api/v1/auth/password-reset/start — always 202, for any email, so it
   *  reveals nothing about which addresses are registered. */
  startPasswordReset(email: string): Promise<PasswordResetStartOut> {
    return request<PasswordResetStartOut>("POST", "/api/v1/auth/password-reset/start", {
      body: { email },
    })
  },

  /** POST /api/v1/auth/password-reset/confirm — 204. Every session is revoked,
   *  so the caller is sent back to log in with the new password. */
  confirmPasswordReset(data: {
    email: string
    code: string
    reset_token: string
    new_password: string
  }): Promise<void> {
    return request<void>("POST", "/api/v1/auth/password-reset/confirm", { body: data })
  },

  /** POST /api/v1/auth/login */
  login(email: string, password: string): Promise<TokenPair> {
    return request<TokenPair>("POST", "/api/v1/auth/login", {
      body: { email, password },
    })
  },

  /** POST /api/v1/auth/refresh */
  refresh(refreshToken: string): Promise<TokenPair> {
    return request<TokenPair>("POST", "/api/v1/auth/refresh", {
      body: { refresh_token: refreshToken },
    })
  },

  /** POST /api/v1/auth/logout */
  logout(refreshToken: string): Promise<void> {
    return request<void>("POST", "/api/v1/auth/logout", {
      body: { refresh_token: refreshToken },
    })
  },

  /** GET /api/v1/auth/me */
  me(accessToken: string): Promise<MeOut> {
    return request<MeOut>("GET", "/api/v1/auth/me", { accessToken })
  },

  /** GET /api/v1/auth/oauth/{provider}/authorize */
  getOAuthUrl(provider: string): Promise<OAuthAuthorizeResponse> {
    return request<OAuthAuthorizeResponse>(
      "GET",
      `/api/v1/auth/oauth/${provider}/authorize`
    )
  },

  /** POST /api/v1/auth/oauth/{provider}/callback */
  oauthCallback(provider: string, code: string, state: string): Promise<TokenPair> {
    return request<TokenPair>("POST", `/api/v1/auth/oauth/${provider}/callback`, {
      body: { code, state },
    })
  },

  /** POST /api/v1/auth/invitations/resolve */
  resolveInvitation(token: string): Promise<InvitationResolveOut> {
    return request<InvitationResolveOut>("POST", "/api/v1/auth/invitations/resolve", {
      body: { token },
    })
  },

  /** POST /api/v1/auth/invitations/accept */
  acceptInvitation(data: InvitationAcceptRequest): Promise<TokenPair> {
    return request<TokenPair>("POST", "/api/v1/auth/invitations/accept", { body: data })
  },
}

export { ApiError }
