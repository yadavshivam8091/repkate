/**
 * WorkspaceEventBus — tiny in-memory pub/sub for the workspace event fanout.
 *
 * The stream hooks publish every accepted domain event here so chat, side panel,
 * workflow editor, and run detail can all read ONE merged local bus instead of
 * each opening its own SSE connection (WORKFLOW_CHAT_STREAM_PLAN, "Frontend
 * Ownership": a top-level workspace provider owns stream lifecycle).
 *
 * Named `WorkspaceEventListener` to avoid clashing with the DOM `EventListener`.
 */

export type WorkspaceEventListener<T> = (event: T) => void

export class WorkspaceEventBus<T> {
  private listeners = new Set<WorkspaceEventListener<T>>()

  /** Deliver `event` to every current subscriber, in subscription order. */
  publish(event: T): void {
    for (const listener of this.listeners) {
      listener(event)
    }
  }

  /** Register a listener; returns its unsubscribe function. */
  subscribe(listener: WorkspaceEventListener<T>): () => void {
    this.listeners.add(listener)
    return () => {
      this.listeners.delete(listener)
    }
  }
}


