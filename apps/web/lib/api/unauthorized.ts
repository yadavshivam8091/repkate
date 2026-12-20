const publicAuthPaths = ["/login", "/signup", "/callback"]

function currentCallbackUrl() {
  const currentPath = `${window.location.pathname}${window.location.search}`
  if (publicAuthPaths.some((path) => currentPath.startsWith(path))) return "/dashboard"
  return currentPath || "/dashboard"
}

export function redirectToLoginOnUnauthorized() {
  if (typeof window === "undefined") return

  const loginUrl = new URL("/login", window.location.origin)
  loginUrl.searchParams.set("callbackUrl", currentCallbackUrl())
  window.location.assign(loginUrl.toString())
}
