"use client"

import { useEffect, useRef, useState } from "react"

/**
 * Count a metric up to its value on first sight, and tick it when it changes.
 *
 * The input is the DISPLAY string the card already renders ("1,234", "94%",
 * "12") — not a raw number — so the animated output keeps the exact prefix,
 * suffix, decimals and thousands separators of the final value. When the count
 * finishes it shows a byte-identical string to the static one, which is the
 * whole point: motion on the way in, no change to the look once landed.
 *
 * Values that are not a clean number (a duration like "2.5s", an em dash) are
 * returned untouched — counting "0s → 2.5s" reads as a glitch, not a reveal.
 *
 * Purpose: state indication on a first load. Reduced motion → the final value,
 * immediately, no animation.
 */

const DURATION_MS = 1150
// Strong ease-out, matching the card entrance curve so the number settling and
// the card landing feel like one motion.
const easeOut = (t: number) => 1 - Math.pow(1 - t, 3)

type Parsed = { prefix: string; value: number; decimals: number; grouped: boolean; suffix: string }

function parse(display: string): Parsed | null {
  const match = /^([^\d-]*)(-?[\d,]+(?:\.\d+)?)(.*)$/.exec(display.trim())
  if (!match) return null
  const [, prefix, numberStr, suffix] = match
  // A letter in the tail (units like "s", "min") means this is not a plain
  // count — leave it alone.
  if (/[a-zA-Z]/.test(suffix)) return null
  const value = Number.parseFloat(numberStr.replace(/,/g, ""))
  if (!Number.isFinite(value)) return null
  const dot = numberStr.indexOf(".")
  return {
    prefix,
    value,
    decimals: dot === -1 ? 0 : numberStr.length - dot - 1,
    grouped: numberStr.includes(","),
    suffix,
  }
}

function format(n: number, p: Parsed): string {
  const fixed = n.toFixed(p.decimals)
  const shown = p.grouped
    ? Number(fixed).toLocaleString(undefined, {
        minimumFractionDigits: p.decimals,
        maximumFractionDigits: p.decimals,
      })
    : fixed
  return `${p.prefix}${shown}${p.suffix}`
}

const prefersReduced = () =>
  typeof window !== "undefined" &&
  window.matchMedia?.("(prefers-reduced-motion: reduce)").matches

export function useCountUp(display: string): string {
  const [text, setText] = useState(display)
  // Where the last animation ended, so a polled update ticks from the number on
  // screen rather than snapping or restarting from zero.
  const fromRef = useRef(0)
  const frameRef = useRef<number | null>(null)

  useEffect(() => {
    const parsed = parse(display)
    if (!parsed || prefersReduced()) {
      setText(display)
      fromRef.current = parsed?.value ?? 0
      return
    }

    const from = fromRef.current
    const to = parsed.value
    if (from === to) {
      setText(format(to, parsed))
      return
    }

    let start: number | null = null
    const tick = (now: number) => {
      if (start === null) start = now
      const progress = Math.min((now - start) / DURATION_MS, 1)
      const current = from + (to - from) * easeOut(progress)
      setText(format(current, parsed))
      if (progress < 1) {
        frameRef.current = requestAnimationFrame(tick)
      } else {
        fromRef.current = to
      }
    }
    frameRef.current = requestAnimationFrame(tick)

    return () => {
      if (frameRef.current !== null) cancelAnimationFrame(frameRef.current)
    }
  }, [display])

  return text
}
