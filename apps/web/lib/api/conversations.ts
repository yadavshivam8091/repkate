import { apiGet, apiPost } from "@/lib/api/client"
import type { Page } from "@/lib/api/types"

const BASE = "/api/v1/conversations"
export type SessionScope = "control_plane" | "workflow" | "assistant" | "app"
export type SessionStatus = "active" | "draft" | "archived"

export type ConversationSession = {
  id: string
  account_id: string
  user_id: string
  scope: SessionScope
  status: SessionStatus
  workflow_id: string | null
  origin_template_id: string | null
  draft_id: string | null
  title: string
  pending_action_json: Record<string, unknown> | null
  last_message_at: string | null
  created_at: string
  updated_at: string
  /** The app this session authors (scope=app) or belongs to (scope=workflow). */
  app_id: string | null
  /** Where an app conversation was looking — null is the app itself, a
   *  workflow id is that piece. Persisted server-side at each turn's end. */
  focus_ref: string | null
}

// Mirrors backend SessionCreate exactly (extra="forbid").
export type CreateSessionRequest = {
  scope: SessionScope
  title?: string | null
  origin_template_id?: string | null
  /** scope=app: the app the session authors (omit — the first turn creates it).
   *  scope=workflow: the session BELONGS to that app, and the workflow it saves
   *  attaches back to the app on its own. */
  app_id?: string | null
}

export type ListSessionsParams = {
  cursor?: string
  limit?: number
}

/** POST /api/v1/conversations/sessions — create a new conversation session. */
export async function createSession(body: CreateSessionRequest): Promise<ConversationSession> {
  return apiPost<ConversationSession>(`${BASE}/sessions`, body)
}

/** GET /api/v1/conversations/sessions/{id} — fetch a session by ID. */
export async function getSession(sessionId: string): Promise<ConversationSession> {
  return apiGet<ConversationSession>(`${BASE}/sessions/${sessionId}`)
}

/** GET /api/v1/conversations/sessions/workflow/{workflow_id} — get or create the
 *  session bound to this workflow. */
export async function getWorkflowSession(workflowId: string): Promise<ConversationSession> {
  return apiGet<ConversationSession>(`${BASE}/sessions/workflow/${workflowId}`)
}

/** GET /api/v1/conversations/sessions/app/{app_id} — open workflow-scoped
 *  sessions belonging to this app. The dedupe set for "Set this up": resume one
 *  of these instead of spawning a twin for the same piece. */
/** The app's OWN chat, get-or-created — one conversation per app, so opening
 *  an app returns to the thread you were having. The counterpart of
 *  `getWorkflowSession`; `listAppWorkflowSessions` below is a different thing
 *  (the piece-building sessions that belong to the app). */
export async function getAppSession(appId: string): Promise<ConversationSession> {
  return apiGet<ConversationSession>(
    `/api/v1/conversations/sessions/app/${encodeURIComponent(appId)}/session`,
  )
}

export async function listAppWorkflowSessions(appId: string): Promise<ConversationSession[]> {
  return apiGet<ConversationSession[]>(`${BASE}/sessions/app/${appId}`)
}

// Mirror the backend MessageOut (conversation_service_v1/schemas.py).
export type MessageRole = "user" | "assistant" | "system"
export type MessagePart = { type: string } & Record<string, unknown>
export type MessageOut = {
  id: string
  role: MessageRole
  created_at: string
  parts: MessagePart[]
  source_kind: string
  status: string
  stop_reason: string | null
  optimistic_id: string | null
  gen_id: number | null
}

/**
 * GET /api/v1/conversations/sessions/{id}/messages — paginated persisted history,
 * newest-first internally, returned oldest-to-newest.
 */
export async function listMessages(
  sessionId: string,
  params: { cursor?: string; limit?: number } = {},
): Promise<Page<MessageOut>> {
  return apiGet<Page<MessageOut>>(`${BASE}/sessions/${sessionId}/messages`, {
    params: { cursor: params.cursor, limit: params.limit ?? 100 },
  })
}

// Each turn is a self-contained POST /sessions/{id}/chat AG-UI SSE stream.
// History is loaded server-side; request only carries the new message.

export type ChatTurnRequest = {
  runId: string
  messageId: string
  text: string
  metadata?: Record<string, unknown>
}

/** Path for POST /{scope}/sessions/{id}/chat — one route per conversation scope
 *  (a workflow chat and an app chat run on different turn logic server-side). */
export function chatTurnPath(sessionId: string, scope: "workflow" | "app"): string {
  return `${BASE}/${scope}/sessions/${sessionId}/chat`
}

/** Where the user actually is, per their browser. "" if the runtime won't say. */
function browserTimezone(): string {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || ""
  } catch {
    return ""
  }
}

/**
 * Wire body for POST /sessions/{id}/chat — a full AG-UI `RunAgentInput`.
 * Also doubles as a clarification-answer endpoint (no separate route in v1).
 *
 * `timezone` rides every turn so the assistant never has to ask for one. It is
 * the browser's CURRENT zone, not the saved profile field — a schedule should
 * follow where the user is, and travelling shouldn't need a settings change.
 */
export function chatTurnBody(
  sessionId: string,
  { runId, messageId, text, metadata }: ChatTurnRequest,
) {
  return {
    thread_id: sessionId,
    run_id: runId,
    state: {},
    messages: [{ id: messageId, role: "user", content: text }],
    tools: [],
    context: [],
    forwarded_props: { timezone: browserTimezone(), ...(metadata ?? {}) },
  }
}
