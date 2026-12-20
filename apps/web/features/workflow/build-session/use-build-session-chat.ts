"use client";

import { useCallback, useState } from "react";

import { getSession } from "@/lib/api/conversations";
import {
  useChatStream,
  useConversationSession,
  useSeedFirstPrompt,
} from "@/features/conversation";

export function useBuildSessionChat(
  routeSessionId: string,
  options: { onTurnEnd?: () => void } = {},
) {
  const session = useConversationSession(routeSessionId);
  const conversationId = session.sessionId;
  const [composedWorkflowId, setComposedWorkflowId] = useState<string | null>(null);
  const boundWorkflowId = composedWorkflowId ?? session.workflowId ?? null;

  // v1 streams no workflow document (no STATE_SNAPSHOT) — a turn ending is the
  // real signal to learn whether authoring bound one, straight off the AG-UI
  // stream closing, not a derived "was streaming, now isn't" effect.
  const onTurnEnd = options.onTurnEnd;
  const refreshBinding = useCallback(() => {
    if (boundWorkflowId || !conversationId) {
      onTurnEnd?.();
      return;
    }
    getSession(conversationId)
      .then((current) => {
        if (current.workflow_id) setComposedWorkflowId(current.workflow_id);
      })
      .catch((error) => {
        console.error("[workflow] session binding refresh failed", error);
      })
      .finally(() => onTurnEnd?.());
  }, [conversationId, onTurnEnd, boundWorkflowId]);

  const chat = useChatStream(session.ready ? conversationId : null, {
    scope: "workflow",
    onFinish: refreshBinding,
  });
  // Authoring is running RIGHT NOW. The progress card outlives the turn (it ends
  // showing every stage done), so its presence alone no longer means "in flight".
  const authoring =
    chat.streaming && chat.progress?.stages.authoring_workflow === "active";
  // `open_panel` arrives mid-stream, so the panel opens the moment the draft is
  // saved — the session refetch below only confirms it a round-trip later.
  const workflowId = chat.openPanel?.workflow_id ?? boundWorkflowId;

  useSeedFirstPrompt(routeSessionId, session.ready, chat.send);

  return {
    chat,
    workflowId,
    /** The app this WORKFLOW session builds a piece for (the "Set this up" hop),
     *  or null for a plain standalone session. Metadata only — never a mode. */
    appId: session.appId,
    ready: session.ready,
    sessionError: session.error,
    compositionStarted: authoring,
  };
}
