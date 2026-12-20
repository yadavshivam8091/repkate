"use client"

import { useCallback, useEffect, useState } from "react"

import type { WorkflowOperation } from "@/lib/api/workflow-operations"
import type { ClarificationItem } from "@/lib/sdk/contract/interactions"

/**
 * The app being created, kept somewhere a page reload cannot lose.
 *
 * This exists for ONE reason: connecting an account is an OAuth redirect. You
 * leave for Google, come back to `/integrations/callback`, and every scrap of
 * React state from the wizard is gone — four steps of work with it. Nothing is
 * created on the server until the last step (deliberately), so the server
 * cannot hold this for us.
 *
 * `sessionStorage`, not `localStorage`: this is the CURSOR, not the work. The
 * work lives on the server from step one — a draft app, its sections, their
 * copied workflows — so a lost tab costs you the place you were standing, and
 * `/apps/new?draft={id}` puts you back. What this still buys is the OAuth round
 * trip: leave for Google mid-step and come back to the same step, not to the
 * top. It follows the idiom the callback already uses for
 * `repkate.oauth-connector:*`.
 */

const KEY = "repkate.app-draft"
const RETURN_KEY = "repkate.app-draft.return"
/** Bumped when the shape below changes, so an old draft is dropped rather than
 *  restored into fields that no longer exist. */
const VERSION = 2

export type PartSource =
  | { kind: "workflow"; id: string }
  | { kind: "template"; id: string }
  /** A section of a marketplace app being cloned. Its plan travels with it, so
   *  the wizard can show and edit it before anything is installed. */
  | { kind: "gallery"; appId: string; sectionId: string }

export type DraftPart = {
  /** Unique per ROW, not per source — the same workflow twice is a real shape
   *  ("Mumbai warehouse", "Delhi warehouse"). */
  key: string
  /** Set once this part is a real section on the server. From then on it is
   *  edited in place rather than sent again at the end. */
  sectionId?: string | null
  /** The COPY made for this app — not the source workflow. Answers typed after
   *  the section exists are applied to this. */
  workflowId?: string | null
  name: string
  source: PartSource
  providers: string[]
  stepCount: number | null
  stepLabels: string[]
  /** Stage labels and column headings, when the source has been designed —
   *  a cloned app has them, a from-scratch one cannot: specs are authored by
   *  each workflow's own publish. */
  stages?: string[]
  columns?: string[]
  /** The source's own validated plan, applied verbatim on create. */
  operations: WorkflowOperation[]
  /** Blanks the plan could not fill, exactly as the card served them — the
   *  plan card is handed these back, so a reduced copy would have to invent
   *  the fields it dropped. */
  asks: ClarificationItem[]
  /** What the user typed for those blanks, by ask key. Kept for the review
   *  summary; the authoritative answers live folded into `operations`. */
  values: Record<string, string>
  /** The plan card has been through once, so its answers are in `operations`
   *  and the card renders settled rather than pending. */
  configured?: boolean
  /** Set when the source cannot be used at all (a template that no longer
   *  validates), so the review step can refuse honestly. */
  error?: string | null
}

export type AppDraft = {
  version: number
  /** The draft app on the server. Created at step one, so nothing after that
   *  is the browser's to lose. Null only before the first Continue. */
  appId: string | null
  /** Set when cloning a marketplace app, which changes how it is created. */
  clone: { appId: string; appName: string } | null
  name: string
  description: string
  accent: string
  icon: string | null
  parts: DraftPart[]
  step: number
}

function emptyDraft(accent: string): AppDraft {
  return {
    version: VERSION,
    appId: null,
    clone: null,
    name: "",
    description: "",
    accent,
    icon: null,
    parts: [],
    step: 0,
  }
}

function read(): AppDraft | null {
  if (typeof window === "undefined") return null
  try {
    const raw = window.sessionStorage.getItem(KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw) as AppDraft
    // A draft from an older shape is worse than no draft: it restores into
    // fields that have moved and reads as corruption.
    return parsed.version === VERSION ? parsed : null
  } catch {
    return null
  }
}

/**
 * Draft state that reloads with the page.
 *
 * Writes on every change rather than on a timer: the whole point is surviving a
 * redirect we do not control the timing of, and the payload is a few hundred
 * bytes.
 */
export function useAppDraft(defaultAccent: string) {
  const [draft, setDraft] = useState<AppDraft>(() => emptyDraft(defaultAccent))
  // Restored in an effect, not in the initializer: reading sessionStorage
  // during render makes the server and client markup disagree.
  const [restored, setRestored] = useState(false)

  useEffect(() => {
    const saved = read()
    if (saved) setDraft(saved)
    setRestored(true)
  }, [])

  useEffect(() => {
    if (!restored) return
    try {
      window.sessionStorage.setItem(KEY, JSON.stringify(draft))
    } catch {
      // A full or blocked store is not worth failing a creation over; the
      // wizard simply stops surviving reloads.
    }
  }, [draft, restored])

  const patch = useCallback(
    (fields: Partial<AppDraft>) => setDraft((current) => ({ ...current, ...fields })),
    [],
  )

  const clear = useCallback(() => {
    try {
      window.sessionStorage.removeItem(KEY)
      window.sessionStorage.removeItem(RETURN_KEY)
    } catch {
      /* ignore */
    }
  }, [])

  return { draft, patch, setDraft, clear, restored }
}

/**
 * Where to come back to after an OAuth round trip.
 *
 * The callback already keeps its own per-`state` entries in sessionStorage and
 * then hard-navigates to `/integrations`; it now checks this first, so a
 * connection started inside the wizard returns to the wizard.
 */
export function rememberReturn() {
  try {
    window.sessionStorage.setItem(
      RETURN_KEY,
      window.location.pathname + window.location.search,
    )
  } catch {
    /* ignore */
  }
}

export function takeReturn(): string | null {
  try {
    const value = window.sessionStorage.getItem(RETURN_KEY)
    if (value) window.sessionStorage.removeItem(RETURN_KEY)
    return value
  } catch {
    return null
  }
}
