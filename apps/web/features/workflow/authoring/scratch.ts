"use client"

import { useCallback, useEffect, useState } from "react"

/**
 * Where you were standing while authoring — not the work itself.
 *
 * The work lives on the server from the first commit: one mutable draft version
 * per workflow, updated in place. This holds only the cursor — which tab you
 * were in, which step you had open, what you had half-typed in chat, where the
 * canvas was panned to.
 *
 * `sessionStorage`, keyed per workflow, for one specific reason: connecting an
 * account is an OAuth redirect, and that wipes every scrap of React state. The
 * app wizard keeps `repkate.app-draft` for exactly this, and authoring has the
 * same hole — add a Slack step, click connect, come back to an empty pane.
 *
 * It also carries the version it was written against. Scratch is NEVER replayed
 * onto a newer version: a restored pane that quietly undoes someone else's edit
 * is worse than one that shows what the document says now.
 */
export type AuthoringTab = "form" | "chat" | "voice" | "template" | "canvas"

export type Scratch = {
  tab: AuthoringTab
  /** The step whose fields are open, or null for the whole workflow. */
  scope: string | null
  /** A half-typed message. Text, so it is safe to restore whatever changed. */
  chatDraft: string
  /** The version this was written against. */
  baseVersionId: string | null
}

const empty = (tab: AuthoringTab): Scratch => ({
  tab,
  scope: null,
  chatDraft: "",
  baseVersionId: null,
})

const keyFor = (id: string) => `repkate.authoring:${id}`

export function useScratch(workflowKey: string, defaultTab: AuthoringTab) {
  const [scratch, setScratch] = useState<Scratch>(() => empty(defaultTab))
  // Restored in an effect, never during render: reading sessionStorage while
  // rendering makes the server and client markup disagree.
  const [restored, setRestored] = useState(false)

  useEffect(() => {
    try {
      const raw = window.sessionStorage.getItem(keyFor(workflowKey))
      if (raw) setScratch({ ...empty(defaultTab), ...(JSON.parse(raw) as Scratch) })
    } catch {
      /* a blocked store is not worth failing over */
    }
    setRestored(true)
  }, [workflowKey, defaultTab])

  useEffect(() => {
    if (!restored) return
    try {
      window.sessionStorage.setItem(keyFor(workflowKey), JSON.stringify(scratch))
    } catch {
      /* ignore */
    }
  }, [scratch, restored, workflowKey])

  const patch = useCallback(
    (fields: Partial<Scratch>) => setScratch((current) => ({ ...current, ...fields })),
    [],
  )

  return { scratch, patch, restored }
}
