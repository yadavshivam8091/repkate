/**
 * The rules about VALUES — what a field shows, what gets stored, and what counts
 * as unanswered.
 *
 * Separate from the components because these are the parts with rules rather than
 * markup: the document stores real JSON and the validator checks it against the
 * capability's schema, so "3" and 3 are not the same answer and "" is not an
 * answer at all.
 */

import type { CapabilityDetail, CapabilityField } from "@/lib/api/integrations"
import type { WorkflowStep } from "@/lib/sdk/contract/workflow-json"

/** `connector.slack.get-file` → the ref a step was authored with. Steps written
 *  before the camelCase contract settled carry the snake_case spelling. */
export function stepRef(step: WorkflowStep & { capability_ref?: string }): string {
  return step.capabilityRef ?? step.capability_ref ?? ""
}

/**
 * The required fields this step has not been given a value for.
 *
 * The check every "is it ready?" answer needs and none of them had: readiness
 * comes from the server and lags a keystroke, while this is the document and the
 * schema, both already in hand.
 */
export function missingRequiredFields(
  step: WorkflowStep,
  capability: CapabilityDetail | undefined,
): string[] {
  if (!capability) return []
  const input = (step.input ?? {}) as Record<string, unknown>
  return capability.fields
    .filter((field) => field.required && isEmpty(input[field.name]))
    .map((field) => field.label)
}

/** Present-but-blank is not filled in: `""` and `[]` are what an untouched form
 *  writes, and treating them as answers is how a step showed "Ready" with
 *  nothing in it. `false` and `0` ARE answers. */
export function isEmpty(value: unknown): boolean {
  if (value === undefined || value === null) return true
  if (typeof value === "string") return value.trim() === ""
  if (Array.isArray(value)) return value.length === 0
  if (typeof value === "object") return Object.keys(value as object).length === 0
  return false
}

/** The document's value, as something an input can show. Objects and arrays are
 *  edited as the JSON they are. */
export function asText(value: unknown): string {
  if (value === undefined || value === null) return ""
  if (typeof value === "string") return value
  if (Array.isArray(value)) return value.map((entry) => String(entry)).join(", ")
  if (typeof value === "object") return JSON.stringify(value)
  return String(value)
}

/**
 * What gets stored for what was typed.
 *
 * The step's `input` is the document's own format, and the validator checks it
 * against the capability's schema — so a number field must store 3, not "3", and
 * an array field must store a list. A blank field stores NOTHING: `undefined`
 * tells the caller to remove the key rather than write an empty string that
 * counts as an answer.
 */
export function coerce(raw: string, type: CapabilityField["type"]): unknown {
  const trimmed = raw.trim()
  if (trimmed === "") return undefined
  switch (type) {
    case "number":
    case "integer": {
      const parsed = Number(trimmed)
      // Not a number yet — keep the text rather than storing NaN. The validator
      // will say so, which is better than silently discarding what was typed.
      return Number.isFinite(parsed) ? parsed : raw
    }
    case "boolean":
      return trimmed === "true"
    case "array":
      // A reference expression is a single value, not a list of one per comma.
      if (trimmed.startsWith("{{")) return [trimmed]
      return trimmed
        .split(",")
        .map((entry) => entry.trim())
        .filter(Boolean)
    case "object":
      try {
        return JSON.parse(trimmed)
      } catch {
        return raw
      }
    default:
      return raw
  }
}
