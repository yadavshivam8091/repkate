"use client"

import { useParams } from "next/navigation"
import { Loader2 } from "lucide-react"

import { useConversationSession } from "@/features/conversation"
import { AppBuildScreen } from "@/features/apps/build/AppBuildScreen"
import { BuildSessionScreen } from "@/features/workflow/build-session/BuildSessionScreen"

/**
 * Scope picks the screen — the ONE branch, here at the boundary and nowhere
 * inside either screen. An app-scope session gets the app builder; everything
 * else (workflow and agent sessions alike) gets the workflow builder, exactly
 * as before. The session read is cached (react-query), so the screen's own
 * chat hook re-reads the same row without a second fetch; a load FAILURE falls
 * through to the workflow screen, which surfaces the error in its chat pane
 * the way it always has.
 */
function SessionScreen({ sessionId }: { sessionId: string }) {
  const session = useConversationSession(sessionId)
  if (!session.ready && !session.error) {
    return (
      <div className="flex min-h-0 flex-1 items-center justify-center">
        <Loader2 className="size-5 animate-spin text-on-surface-variant" />
      </div>
    )
  }
  return session.scope === "app" ? (
    <AppBuildScreen sessionId={sessionId} />
  ) : (
    <BuildSessionScreen sessionId={sessionId} />
  )
}

export default function BuildSessionPage() {
  const params = useParams<{ id: string }>()
  return <SessionScreen key={params.id} sessionId={params.id} />
}
