"use client"

let accessToken: string | null = null
let expiresAt: number | null = null
let hydrated = false
const waiters = new Set<() => void>()

export function setClientAuthState(
  token: string | null | undefined,
  tokenExpiresAt?: number | null,
  isHydrated = true,
) {
  accessToken = token ?? null
  expiresAt = tokenExpiresAt ?? null
  hydrated = isHydrated

  if (hydrated) {
    for (const resolve of waiters) resolve()
    waiters.clear()
  }
}

export function getClientAccessToken() {
  return accessToken
}

export function getClientAccessTokenExpiresAt() {
  return expiresAt
}

export function isClientAuthHydrated() {
  return hydrated
}

export function waitForClientAuthHydration(): Promise<void> {
  if (hydrated) return Promise.resolve()

  return new Promise((resolve) => {
    waiters.add(resolve)
  })
}
