/**
 * RepKate Frontend SDK — the client half of the live workflow experience.
 *
 * Consumes the backend's typed event stream + workflow_json shared state and
 * exposes what the app actually consumes: the event contract, the run event
 * stream, and the connection flows.
 *
 * The 3D graph loader, the JSON-patch stream reducer, the text renderer and a
 * second capabilities client were also exported here and had no callers — the
 * graph is React Flow via `graph/layout`, the chat stream is
 * `features/conversation`, and capabilities come from `lib/api/integrations`.
 *
 * See docs/FRONTEND_SDK.md for the locked stack, rationale, and bundle policy.
 */

export * from "./contract"
export * from "./stream"
export * from "./connections"
