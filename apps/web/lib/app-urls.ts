/**
 * Where workflow apps are mounted — the ONE place that knows, shared by both
 * surfaces (the platform links INTO apps; apps link back OUT). Three eras, same call sites:
 *
 *   1. today (no env set):      /workflowapp/{slug}    same origin
 *   2. generic subdomain:       workflowapp.repkate.com/{slug}
 *   3. per-slug subdomain:      {slug}.repkate.com     (edit appUrl only)
 *
 * A raw platform path hardcoded inside `workflow-app/**` is a bug: it 404s the
 * moment apps are served from their own host.
 */

/** Platform origin for links OUT of an app (settings, gallery). Empty while
 *  both surfaces share one origin; absolute once apps move to a subdomain. */
const PLATFORM_ORIGIN = process.env.NEXT_PUBLIC_PLATFORM_ORIGIN ?? ""

/** The app surface's own origin, e.g. `https://workflowapp.repkate.com`.
 *  Unset in dev → same-origin path mounting. */
const APP_ORIGIN = process.env.NEXT_PUBLIC_APP_ORIGIN ?? ""

/** Links out of the app, back to the RepKate platform. */
export function platformUrl(path: string): string {
  return `${PLATFORM_ORIGIN}${path}`
}

/** Links to (or within) one app. */
export function appUrl(slug: string, path = ""): string {
  const suffix = path && !path.startsWith("/") ? `/${path}` : path
  // Era 2: generic subdomain serves each app at its slug root.
  if (APP_ORIGIN) return `${APP_ORIGIN}/${slug}${suffix}`
  // Era 1: same origin, internal mount.
  return `/workflowapp/${slug}${suffix}`
}

/** The read-only preview of a PUBLIC app, rendered by the app surface.
 *
 *  Keyed by app id, not slug: a gallery app has not been installed, so the
 *  caller has no slug for it. Same origin story as `appUrl` — this follows the
 *  app surface wherever it is mounted. */
export function appPreviewUrl(appId: string): string {
  return `${APP_ORIGIN}/workflowapp/preview/${encodeURIComponent(appId)}`
}

/** One section of an app, chrome-free, for framing inside the builder.
 *
 *  The platform may not import the renderer (lint), so the only way to show a
 *  section as it really looks is to frame the app surface. `embed` drops the
 *  app's own rail and top bar so the builder can draw its own around it. */
export function appSectionEmbedUrl(slug: string, sectionId: string): string {
  return appUrl(slug, `/sections/${encodeURIComponent(sectionId)}?embed=1`)
}
