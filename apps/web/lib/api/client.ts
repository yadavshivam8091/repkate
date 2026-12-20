"use client"

/**
 * Typed fetch wrapper for the RepKate backend.
 * Calls the backend directly from the browser and attaches the current backend
 * bearer token from the client auth store in one place.
 */

import { getClientAccessToken } from "@/lib/auth-client-store"
import {
  getClientAccessTokenExpiresAt,
  isClientAuthHydrated,
  setClientAuthState,
  waitForClientAuthHydration,
} from "@/lib/auth-client-store"
import { getSession } from "next-auth/react"
import { redirectToLoginOnUnauthorized } from "@/lib/api/unauthorized"

export const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_BASE_URL ?? process.env.NEXT_PUBLIC_API_URL ?? ""


export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
    public readonly detail?: unknown,
  ) {
    super(message)
    this.name = "ApiError"
  }
}

function formatErrorDetail(detail: unknown): string | null {
  if (typeof detail === "string" && detail.trim()) return detail
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item) => {
        if (!item || typeof item !== "object") return null
        const value = item as { loc?: unknown; msg?: unknown }
        const message = typeof value.msg === "string" ? value.msg : null
        if (!message) return null
        const location = Array.isArray(value.loc)
          ? value.loc.filter((part) => typeof part === "string" || typeof part === "number").join(".")
          : null
        return location ? `${location}: ${message}` : message
      })
      .filter((message): message is string => message !== null)
    return messages.length ? messages.join("; ") : null
  }
  if (detail && typeof detail === "object") {
    const value = detail as { detail?: unknown; message?: unknown }
    if (typeof value.message === "string" && value.message.trim()) {
      return value.message
    }
    if (typeof value.detail === "string" && value.detail.trim()) {
      return value.detail
    }
  }
  return null
}

type RequestOptions = {
  params?: Record<string, string | number | null | undefined>
  signal?: AbortSignal
  requireAuth?: boolean
  headers?: HeadersInit
}

function buildUrl(path: string, params?: RequestOptions["params"]): string {
  const base = API_BASE_URL || ""
  const url = new URL(`${base}${path}`, base || "http://localhost")
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null) url.searchParams.set(key, String(value))
    }
  }
  return base ? url.toString() : `${url.pathname}${url.search}`
}

async function getAuthHeaders(requireAuth = true): Promise<Record<string, string>> {
  if (!isClientAuthHydrated()) {
    await waitForClientAuthHydration()
  }

  let token = getClientAccessToken()
  const expiresAt = getClientAccessTokenExpiresAt()

  if (requireAuth && (!token || !expiresAt || Date.now() >= expiresAt - 30_000)) {
    token = await refreshClientSession()
  }

  if (!token && requireAuth) {
    redirectToLoginOnUnauthorized()
    throw new ApiError(401, "Unauthorized")
  }

  return token ? { Authorization: `Bearer ${token}` } : {}
}

// Single-flight guard: collapses concurrent refresh calls into one rotation.
let sessionRefreshInFlight: Promise<string | null> | null = null

async function refreshClientSession(): Promise<string | null> {
  if (sessionRefreshInFlight) return sessionRefreshInFlight
  sessionRefreshInFlight = (async () => {
    try {
      const session = await getSession()
      setClientAuthState(session?.accessToken, session?.expiresAt, true)
      return session?.accessToken ?? null
    } finally {
      sessionRefreshInFlight = null
    }
  })()
  return sessionRefreshInFlight
}

async function refreshClientAuthToken() {
  return refreshClientSession()
}

/**
 * Fresh bearer token for non-`apiFetch` transports (the SSE stream core).
 * Same hydration + near-expiry refresh rules as REST calls — ONE auth path.
 */
export async function getFreshAccessToken(): Promise<string | null> {
  const headers = await getAuthHeaders(true).catch(() => null)
  if (!headers) return null
  const bearer = headers.Authorization
  return bearer ? bearer.replace(/^Bearer /, "") : null
}

async function handleResponse<T>(res: Response, path: string, method: string): Promise<T> {
  if (!res.ok) {
    if (res.status === 401 && typeof window !== "undefined") {
      redirectToLoginOnUnauthorized()
      throw new ApiError(401, "Unauthorized")
    }
    let message = `${method} ${path} failed (${res.status})`
    let detail: unknown
    try {
      detail = await res.json()
      const envelope =
        detail && typeof detail === "object"
          ? (detail as { error?: unknown; detail?: unknown; message?: unknown })
          : undefined
          // The app's error envelope: {"error": {"code", "message", "details"}}
          // FastAPI HTTPExceptions use {"detail": ...}. Check both shapes.
          message = formatErrorDetail(
        (envelope?.error && typeof envelope.error === "object"
          ? (envelope.error as { message?: unknown }).message
          : undefined) ?? envelope?.detail ?? envelope?.message ?? detail,
      ) ?? message
    } catch {
      // ignore parse failure
    }
    throw new ApiError(res.status, message, detail)
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}

async function apiFetch(path: string, init: RequestInit = {}, opts: RequestOptions = {}) {
  const requireAuth = opts.requireAuth ?? true
  const url = buildUrl(path, opts.params)

  const run = async () => {
    const authHeaders = await getAuthHeaders(requireAuth)
    const headers = new Headers(init.headers)

    for (const [key, value] of Object.entries(authHeaders)) {
      headers.set(key, value)
    }
    if (opts.headers) {
      new Headers(opts.headers).forEach((value, key) => headers.set(key, value))
    }

    return fetch(url, {
      ...init,
      headers,
      signal: opts.signal,
    })
  }

  let response = await run()
  if (response.status === 401 && requireAuth) {
    const refreshedToken = await refreshClientAuthToken()
    if (!refreshedToken) {
      redirectToLoginOnUnauthorized()
      return response
    }
    response = await run()
  }

  return response
}

export async function apiGet<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await apiFetch(
    path,
    {
      method: "GET",
      headers: { Accept: "application/json" },
    },
    opts,
  )
  return handleResponse<T>(res, path, "GET")
}

export async function apiPost<T>(
  path: string,
  body: unknown,
  opts: RequestOptions = {},
): Promise<T> {
  const res = await apiFetch(
    path,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(body),
    },
    opts,
  )
  return handleResponse<T>(res, path, "POST")
}

export async function apiPatch<T>(
  path: string,
  body: unknown,
  opts: RequestOptions = {},
): Promise<T> {
  const res = await apiFetch(
    path,
    {
      method: "PATCH",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
      },
      body: JSON.stringify(body),
    },
    opts,
  )
  return handleResponse<T>(res, path, "PATCH")
}

export async function apiDelete<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await apiFetch(
    path,
    {
      method: "DELETE",
      headers: { Accept: "application/json" },
    },
    opts,
  )
  return handleResponse<T>(res, path, "DELETE")
}
