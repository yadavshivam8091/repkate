"use client"

import { useEffect, useRef, useState } from "react"
import { Plus } from "lucide-react"

import { cn } from "@/lib/utils"

import { ITEM, ITEM_ACTIVE, ITEM_REST } from "./rail"

/** The app tells the builder someone wants a section, and where the body it
 *  should draw into begins. The builder tells the app when it has closed. */
export const ADD_SECTION_MESSAGE = "repkate:add-section"
export const ADD_SECTION_CLOSED = "repkate:add-section-closed"

/**
 * `+ Add section`, under the app's own sections — but only when the builder
 * asked for it (`?edit=1`).
 *
 * The app cannot add a section to itself; that is the builder's picker. So this
 * entry does two things: it reports where the body starts, so the builder can
 * draw the picker exactly where every other rail item's content appears, and it
 * holds the SELECTED state while that picker is open — because from a person's
 * side this is a rail item like any other, and a rail item you are looking at
 * is lit.
 */
export function AddSectionEntry() {
  const [active, setActive] = useState(false)
  const button = useRef<HTMLButtonElement>(null)

  // The rail's own current link is server-rendered and has no idea the body has
  // been taken over, so the flag is set on the rail itself and the styling
  // stands down from there — see `ITEM_ACTIVE`.
  useEffect(() => {
    const rail = button.current?.closest("nav")
    if (!rail) return
    if (active) rail.setAttribute("data-picking", "")
    else rail.removeAttribute("data-picking")
  }, [active])

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if ((event.data as { type?: unknown })?.type === ADD_SECTION_CLOSED) setActive(false)
    }
    window.addEventListener("message", onMessage)
    return () => window.removeEventListener("message", onMessage)
  }, [])

  return (
    <button
      ref={button}
      type="button"
      data-add-section=""
      aria-current={active ? "page" : undefined}
      onClick={(event) => {
        setActive(true)
        // The parent knows neither where a control inside this document sits nor
        // how wide this rail is — different document, different coordinate
        // space. Both travel with the message so the picker lands on the body's
        // left edge rather than a guessed offset.
        const rect = event.currentTarget.getBoundingClientRect()
        const railWidth = event.currentTarget.closest("nav")?.getBoundingClientRect().width ?? 0
        window.parent?.postMessage({ type: ADD_SECTION_MESSAGE, railWidth, top: rect.top }, "*")
      }}
      className={cn(ITEM, active ? ITEM_ACTIVE : ITEM_REST, "cursor-pointer")}
    >
      <Plus />
      <span className="truncate">Add section</span>
    </button>
  )
}
