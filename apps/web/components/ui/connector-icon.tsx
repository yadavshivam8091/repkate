"use client"

/**
 * ConnectorIcon — THE connector/integration icon, everywhere. One component,
 * any size, real brand colors, no hardcoded connector list:
 *
 *   <ConnectorIcon connector="slack" size={20} />
 *
 * Resolution order:
 *   1. Cache-first brand icon lookup (`useConnectorIcon` — instant if already
 *      cached; fetches from BE otherwise, see lib/hooks/use-capability-icons.ts)
 *   2. Generic Lucide tile keyed by connector slug (`matchConnector`)
 *
 * simple-icons (the source behind step 1) ships its SVGs with NO fill at all —
 * deliberately colorless, meant to be inlined and colored via CSS `currentColor`,
 * NOT used via `<img src>` (which always renders them black — there's no way
 * for an <img>'s CSS `color` to reach inside the image it references). So this
 * fetches the raw SVG text, injects `fill="currentColor"`, and renders it
 * inline inside a span carrying the real brand color — see
 * lib/connector-brand-colors.ts. An unknown brand color, a failed SVG fetch, or
 * a missing icon URL all fall through to step 2, so this never renders blank.
 */

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"

import { useConnectorIcon } from "@/lib/hooks/use-capability-icons"
import { CONNECTOR_BRAND_COLORS } from "@/lib/connector-brand-colors"
import { matchConnector } from "@/lib/icon-registry"
import { cn } from "@/lib/utils"

const ONE_WEEK_MS = 7 * 24 * 60 * 60 * 1000

/** Colorable SVG markup, or `null` when the icon is a raster image.
 *
 *  Not every icon is an SVG: self-hosted provider logos are PNGs served by the
 *  backend. Those cannot be recolored or inlined, so this returns null for them
 *  and the component renders a plain <img> instead — reading a PNG with
 *  `res.text()` and injecting a fill would produce garbage markup. The branch is
 *  on the response's own content-type, not the URL, because the backend route
 *  carries no file extension. */
function useColorableSvg(iconUrl: string | null | undefined) {
  return useQuery({
    queryKey: ["connector-icon-svg", iconUrl],
    queryFn: async () => {
      const res = await fetch(iconUrl!)
      if (!res.ok) throw new Error(`icon fetch failed: ${res.status}`)
      const contentType = res.headers.get("content-type") ?? ""
      if (!contentType.includes("svg")) {
        return null
      }
      const raw = await res.text()
      // simple-icons paths carry no fill of their own — set it on the root
      // <svg> so CSS `currentColor` (from the wrapping span's `color`) cascades
      // down to every path that doesn't already override it.
      return raw.includes("fill=") ? raw : raw.replace("<svg", '<svg fill="currentColor"')
    },
    enabled: !!iconUrl,
    staleTime: ONE_WEEK_MS,
    gcTime: Number.POSITIVE_INFINITY,
    retry: 1,
  })
}

export function ConnectorIcon({
  connector,
  size = 20,
  className,
}: {
  /** Connector slug, e.g. "slack", "gmail", "gst" — same slug used everywhere
   *  else (capability refs, connection routes). */
  connector: string
  /** Square size in px. */
  size?: number
  className?: string
}) {
  const iconUrl = useConnectorIcon(connector)
  const { data: svg, isError, isSuccess } = useColorableSvg(iconUrl)
  const color = CONNECTOR_BRAND_COLORS[connector]

  // A raster icon we host: render it directly. Brand color does not apply — the
  // PNG already carries the provider's own colors.
  // `isSuccess && svg === null` means "resolved, and it is a raster" — checking
  // only `!svg` would also be true while still loading, flashing an uncolored
  // <img> before an SVG swapped itself in.
  if (iconUrl && isSuccess && svg === null) {
    return (
      <RasterIcon
        src={iconUrl}
        alt={connector}
        size={size}
        fallback={<ConnectorFallback connector={connector} size={size} className={className} />}
        className={cn("inline-block shrink-0 rounded object-contain", className)}
      />
    )
  }

  if (svg && !isError) {
    return (
      <span
        role="img"
        aria-label={connector}
        className={cn("inline-flex shrink-0 [&_svg]:size-full", className)}
        style={{ width: size, height: size, color: color ?? "currentColor" }}
        dangerouslySetInnerHTML={{ __html: svg }}
      />
    )
  }

  return <ConnectorFallback connector={connector} size={size} className={className} />
}

function RasterIcon({
  src, alt, size, fallback, className,
}: {
  src: string; alt: string; size: number; fallback: React.ReactNode; className?: string;
}) {
  const [failed, setFailed] = useState(false)
  if (failed) return fallback
  // eslint-disable-next-line @next/next/no-img-element
  return (
    <img
      src={src} alt={alt} width={size} height={size} loading="lazy"
      className={className} style={{ width: size, height: size }}
      onError={() => setFailed(true)}
    />
  )
}

function ConnectorFallback({
  connector, size, className,
}: {
  connector: string; size: number; className?: string;
}) {
  const meta = matchConnector(connector)
  const Icon = meta.icon
  return (
    <div
      className={cn("flex shrink-0 items-center justify-center rounded-lg", meta.tile, className)}
      style={{ width: size, height: size }}
    >
      <Icon style={{ width: size * 0.6, height: size * 0.6 }} />
    </div>
  )
}
