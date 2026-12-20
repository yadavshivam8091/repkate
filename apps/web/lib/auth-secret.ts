export const authSecret =
  process.env.AUTH_SECRET ??
  (process.env.NODE_ENV === "development"
    ? "repkate-web-platform-local-dev-auth-secret-change-before-production"
    : undefined)
