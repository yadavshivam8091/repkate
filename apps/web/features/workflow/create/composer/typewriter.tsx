"use client"

import { useEffect, useRef } from "react"

/**
 * The empty composer, typing example sentences to itself.
 *
 * A static "Describe the workflow you want…" tells you the shape of the answer;
 * these tell you the RANGE of it — GST returns, payroll, reconciliation — which
 * is the thing a person staring at an empty box actually doesn't know. Written
 * into a ref rather than React state on purpose: it retypes every ~90ms, and
 * re-rendering the composer that often to animate a placeholder would make
 * typing into it feel heavy.
 *
 * Lives in its own file so the plain-textarea composer can show it without
 * importing the rich editor (and all of tiptap) to get at it.
 */
export function TypewriterPlaceholder({ phrases }: { phrases: string[] }) {
  const ref = useRef<HTMLSpanElement>(null)

  useEffect(() => {
    let phraseIdx = 0
    let charIdx = 0
    let deleting = false
    let timer: ReturnType<typeof setTimeout>
    const tick = () => {
      const phrase = phrases[phraseIdx % phrases.length] ?? ""
      charIdx += deleting ? -1 : 1
      if (ref.current) ref.current.textContent = phrase.slice(0, Math.max(0, charIdx))
      let speed = deleting ? 40 : 90
      if (!deleting && charIdx >= phrase.length) {
        deleting = true
        // Hold on the finished sentence long enough to read it.
        speed = 1800
      } else if (deleting && charIdx <= 0) {
        deleting = false
        phraseIdx = (phraseIdx + 1) % phrases.length
        speed = 450
      }
      timer = setTimeout(tick, speed)
    }
    tick()
    return () => clearTimeout(timer)
  }, [phrases])

  return (
    <div className="pointer-events-none absolute inset-0 text-sm leading-relaxed text-on-surface-variant">
      <span ref={ref} />
    </div>
  )
}
