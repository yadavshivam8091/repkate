/** Chat thread UI atoms — each maps to one stream concept.
 *
 *  Only what the thread actually renders. `ConnectionCard`, `SuggestionChips`,
 *  `ChatErrorCard`, `ConnectionBanner` and `WorkingIndicator` were exported here
 *  too and imported by nobody — the pane composes `ChatStatusArea` instead, which
 *  owns the last three.
 */

export { ClarificationCard } from "./clarification-card";
export type { ClarificationCardProps } from "./clarification-card";
export { ExecutionCard } from "./execution-card";
// Shared with every other authoring surface — see features/plan-card. Re-exported
// here so chat's own imports read like the rest of its thread atoms.
export { PlanCardStack } from "@/features/plan-card";
export type { PlanCardStackProps } from "@/features/plan-card";
export { TurnProgressCard } from "./turn-progress-card";
export { ChatStatusArea, Dot } from "./chat-status";
