"use client"

import { useState } from "react"
import { useRouter } from "next/navigation"
import { nanoid } from "nanoid"
import { toast } from "sonner"

import { createSession, getWorkflowSession } from "@/lib/api/conversations"
import type { TemplateListItemOut } from "@/lib/api/templates"
import { seedChat, type ChatMessage } from "@/features/conversation"

type TemplateStartRef = {
  id: string
  name: string
}

/**
 * Session-first workflow entry points. Every builder route is `/chat/{session_id}`.
 *
 * - New chat (free text) → create an unbound draft session; chat's own
 *   composer builds the workflow from there.
 * - Template             → create a session and seed a template-setup turn
 *   (`template_setup` metadata). The backend answers with the plan card —
 *   the SAME card authoring uses — deterministically, no model; the workflow
 *   is created when the user approves it. (The old popup form is gone.)
 * - Existing workflow    → get-or-create the workflow's ONE sticky session via
 *   the dedicated endpoint (the backend unique index guarantees the same
 *   thread on any device), not `createSession`.
 */
export function useStartWorkflow() {
  const router = useRouter()
  const [busyTemplateId, setBusyTemplateId] = useState<string | null>(null)
  const [starting, setStarting] = useState(false)

  /** `input` carries HOW they were describing it — a person who chose Talk on
   *  the create page should still be talking when the builder opens. It rides
   *  the URL rather than state because a route change wipes state; `mode=` is
   *  taken (it means "open on a blank canvas"), so this is its own param. */
  const openNewChat = async (
    seed: Omit<ChatMessage, "id" | "role">,
    input?: "chat" | "talk" | "show",
  ) => {
    const session = await createSession({ scope: "workflow" })
    seedChat(session.id, [{ id: nanoid(), role: "user", ...seed }])
    const query = input && input !== "chat" ? `?input=${input}` : ""
    router.push(`/chat/${session.id}${query}`)
  }

  return {
    busyTemplateId,
    /** In flight between the click and the route change. Callers MUST disable
     *  their trigger on it: `createSession` + `router.push` is a round-trip
     *  with no visible change, so a second click lands on a live button and
     *  creates a second orphan session. */
    starting,
    startFromText: (text: string, input?: "chat" | "talk" | "show") => {
      if (starting) return
      setStarting(true)
      // Session creation is a network call now — a transient backend blip must
      // surface as a retry toast, not a dead button + unhandled console error.
      openNewChat({ content: text }, input).catch(() => {
        toast.error("Couldn't start the workflow. Please try again.")
        // Only cleared on FAILURE. On success this hook unmounts with the page
        // during `router.push`; resetting there would flash the buttons live
        // again for the frame before navigation commits.
        setStarting(false)
      })
    },
    /** "Use" — opens a chat whose first turn asks the backend for the
     *  template's setup card. Nothing is created until the card is approved. */
    startTemplate: async (template: TemplateStartRef) => {
      setBusyTemplateId(template.id)
      try {
        await openNewChat({
          content: `Set up the "${template.name}" template`,
          metadata: { template_setup: template.id },
        })
      } catch {
        toast.error("Couldn't open that template. Please try again.")
      } finally {
        setBusyTemplateId(null)
      }
    },
    /**
     * Open the builder with nothing in it, in a chosen mode.
     *
     * For "build your own" when the first move is NOT a sentence: picking Canvas
     * means the palette is the prompt, so there is nothing to seed the thread
     * with. The mode travels in the URL rather than in state, so the builder
     * opens on it after the route change.
     */
    startBlank: async (mode: "chat" | "canvas") => {
      if (starting) return
      setStarting(true)
      try {
        const session = await createSession({ scope: "workflow" })
        router.push(`/chat/${session.id}?mode=${mode}`)
      } catch {
        toast.error("Couldn't open the builder. Please try again.")
        setStarting(false)
      }
    },
    /** Open an existing workflow's builder — resolves its sticky session, then routes. */
    openWorkflow: async (workflowId: string) => {
      try {
        const session = await getWorkflowSession(workflowId)
        router.push(`/chat/${session.id}`)
      } catch {
        toast.error("Couldn't open the builder. Please try again.")
      }
    },
    previewTemplate: (template: TemplateListItemOut) => router.push(`/templates/${template.id}`),
  }
}
