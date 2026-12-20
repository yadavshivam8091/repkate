/**
 * The plan card — every authoring surface's one way to show a proposed
 * workflow and collect what it still needs.
 *
 * It lives here rather than under `features/conversation/` because chat is only
 * one of the surfaces that shows it: opening a template directly, installing an
 * app, and building an app from templates all render the identical card with a
 * deterministic plan behind it instead of a model's. Chat is the reference
 * implementation, not the owner.
 *
 * Fully prop-driven — `{ interaction, status, onRespond }` — so the surface
 * decides what "approve" means: resuming a paused tool call in chat, or saving
 * a draft everywhere else.
 *
 * NOT used by `workflow-app/`. An app surface never shows a plan: its section
 * titles are capability names and its change labels are operation names, which
 * is exactly the vocabulary an app may never speak.
 */

export { PlanCardStack } from "./plan-card";
export type { PlanCardStackProps } from "./plan-card";

/** The card wired to a template, for every surface that has no chat session. */
export { TemplateSetup } from "./template-setup";
