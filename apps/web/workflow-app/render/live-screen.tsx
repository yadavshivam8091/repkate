"use client"

/**
 * The screen being put together, while the builder is composing it.
 *
 * The builder frames this app in an iframe and cannot import the renderer (the
 * two surfaces never import each other), so the lines it streams arrive by
 * message. Each line is one block landing on the page; between turns nothing
 * arrives and the saved screen below is what shows.
 */

import { useCallback, useEffect, useRef, useState, type ReactNode } from "react"
import { useRouter } from "next/navigation"

import { LayoutRenderer } from "./walk"
import { apply, type Patch, type Screen } from "./patch"
import type { RenderCtx } from "./context"

/** Must match the builder's own constant — spelled on both sides on purpose. */
const LAYOUT_MESSAGE = "repkate:layout"

/** How long one block waits before the next lands. Long enough to see the page
 *  being put together, short enough that nobody waits for it. */
const STEP_MS = 90

export function LiveScreen({
  ctx,
  section,
  children,
}: {
  ctx: RenderCtx
  /** The section this page shows; lines for any other are not ours. */
  section: string
  children: ReactNode
}) {
  const [screen, setScreen] = useState<Screen | null>(null)
  const queue = useRef<Patch[]>([])
  const taken = useRef(0)
  const timer = useRef<number | null>(null)
  const router = useRouter()

  const pump = useCallback(() => {
    if (timer.current !== null) return
    // Asked for less motion: the finished screen, without the assembly.
    const atOnce = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    const step = () => {
      const batch = atOnce ? queue.current.splice(0) : queue.current.splice(0, 1)
      if (batch.length === 0) {
        timer.current = null
        return
      }
      setScreen((current) => batch.reduce(apply, current))
      timer.current = window.setTimeout(step, STEP_MS)
    }
    step()
  }, [])

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      const data = event.data as { type?: unknown; live?: unknown; layouts?: unknown }
      if (data?.type !== LAYOUT_MESSAGE) return
      // The turn ended: what was saved is the truth, so re-read the page.
      if (!data.live) {
        if (taken.current === 0) return
        queue.current = []
        taken.current = 0
        setScreen(null)
        router.refresh()
        return
      }
      const lines = (Array.isArray(data.layouts) ? data.layouts : [])
        .filter((entry): entry is { section: string; patches: Patch[] } =>
          !!entry && entry.section === section && Array.isArray(entry.patches))
        .flatMap((entry) => entry.patches)
      if (lines.length <= taken.current) return
      queue.current.push(...lines.slice(taken.current))
      taken.current = lines.length
      pump()
    }
    window.addEventListener("message", onMessage)
    return () => {
      window.removeEventListener("message", onMessage)
      if (timer.current !== null) window.clearTimeout(timer.current)
      timer.current = null
    }
  }, [section, pump, router])

  if (!screen) return <>{children}</>
  return <LayoutRenderer iface={screen} ctx={ctx} />
}
