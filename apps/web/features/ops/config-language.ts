/**
 * The words the read-only configuration view is allowed to show.
 *
 * A template's steps are authored in the document's own shorthand — field keys
 * like `report_to`, reference tokens like `{{$.steps.s_score.output.band}}`, a
 * `when` clause, an `on_failure` strategy. None of that is anything a person
 * would say out loud, and the product's rule is that none of it is ever shown.
 * These functions turn each piece into one plain sentence, so the view can stay
 * markup and hand every phrasing decision here — which is also the only part
 * with branches worth a check (see config-language.check.ts).
 *
 * Schedules are the one exception: they go through `describeSchedule` in
 * lib/schedule.ts, which already refuses to print a cron expression.
 */

/** `report_to` / `body-type` → `Report to`. A field key or an id, into words. */
export function humanise(raw: string): string {
  const words = raw.replace(/[-_]+/g, " ").trim()
  if (!words) return ""
  return words.charAt(0).toUpperCase() + words.slice(1)
}

/** `connector.tally.outstanding_by_party` → `tally`. Only a three-part
 *  `connector.*` ref names a provider; anything else has none. */
export function providerOf(ref: string): string | null {
  const parts = ref.split(".")
  return parts.length >= 3 && parts[0] === "connector" ? parts[1] : null
}

/** Every `{{$.path}}` token in a string, for splitting text from references. */
export const REF_TOKEN = /\{\{\s*\$\.[^}]+\}\}/g

/** True when the whole value is one reference and nothing else — the common
 *  case (`"{{$.inputs.tally_company}}"`), worth rendering as a single chip. */
export function isRefToken(value: unknown): value is string {
  return typeof value === "string" && /^\{\{\s*\$\.[^}]+\}\}$/.test(value.trim())
}

/** How the view looks a name up. The component builds these from the document
 *  (steps and triggers by id, inputs by name); the helpers stay pure so a fake
 *  context can drive the check. */
export type NameContext = {
  /** A step or trigger id → its authored name, or a humanised id if unnamed. */
  stepName: (id: string) => string
  /** A workflow input's name → its label, or a humanised name if unlabelled. */
  inputLabel: (name: string) => string
}

/**
 * One reference token → the words behind it.
 *
 *   {{$.inputs.report_to}}            → `Setup: Who can hold or release a dispatch`
 *   {{$.steps.s_score.output.band}}   → `Score the risk against your policy → Band`
 *   {{$.steps.new_deal.output.result}}→ `New deal appears`   (the trigger's name)
 *
 * Accepts the token with or without its `{{ }}` wrapper and an optional `$.`
 * prefix, so a `when.ref` (stored bare, e.g. `steps.s.output.approved`) and an
 * `input` token both resolve through here.
 */
export function refToWords(raw: string, ctx: NameContext): string {
  const path = raw.replace(/\{\{\s*\$?\.?|\}\}/g, "").replace(/^\$\./, "").trim()
  const parts = path.split(".")
  if (parts[0] === "inputs" && parts[1]) {
    return `Setup: ${ctx.inputLabel(parts[1])}`
  }
  if (parts[0] === "steps" && parts[1]) {
    const name = ctx.stepName(parts[1])
    // `steps.<id>.output.<field>` — the field is what was read, worth naming;
    // `steps.<id>.output` on its own is the whole result, so just the step.
    const leaf = parts.length > 3 ? parts[parts.length - 1] : ""
    return leaf ? `${name} → ${humanise(leaf)}` : name
  }
  return humanise(parts[parts.length - 1] ?? path)
}

/** `true` → `Yes`, `false` → `No`, everything else as written. */
export function valueWord(value: unknown): string {
  if (value === true) return "Yes"
  if (value === false) return "No"
  return String(value)
}

/**
 * A step's `when` clause → "Only when …", or null when there is nothing worth
 * saying. The simple `{ref, equals}` shape the templates use gets a full
 * sentence; a boolean tree (`and`/`or`/`not`) is too much to phrase and gets a
 * plain "in certain cases".
 */
export function conditionToWords(
  when: Record<string, unknown> | null | undefined,
  ctx: NameContext,
): string | null {
  if (!when || typeof when !== "object") return null
  const ref = when.ref
  if (typeof ref === "string") {
    const subject = refToWords(ref, ctx)
    if ("equals" in when) return `Only when “${subject}” is ${valueWord(when.equals)}`
    if ("exists" in when) return `Only when “${subject}” has a value`
    return `Only when “${subject}” matches`
  }
  if ("and" in when || "or" in when || "not" in when) return "Only in certain cases"
  return null
}

/** A step's `on_failure` → one sentence, or null when it carries no strategy. */
export function failureToWords(onFailure: unknown): string | null {
  if (!onFailure || typeof onFailure !== "object") return null
  const strategy = (onFailure as { strategy?: unknown }).strategy
  const notify = (onFailure as { notify?: unknown }).notify === true
  const base =
    strategy === "skip"
      ? "If this step can’t run, skip it and carry on."
      : strategy === "human_takeover"
        ? "If this step can’t run, a person is asked to take over."
        : strategy === "fail"
          ? "If this step can’t run, the automation stops here."
          : null
  if (!base) return null
  return notify ? `${base} You’re notified.` : base
}

/** An event trigger → "Starts when …". Schedule triggers never reach here; they
 *  are described by `describeSchedule` so the cron is never printed. */
export function eventTriggerToWords(ref: string): string {
  const provider = providerOf(ref)
  const action = humanise(ref.split(".").pop() ?? ref).toLowerCase()
  return provider ? `Starts when ${action} in ${humanise(provider)}.` : `Starts when ${action}.`
}

/** Field keys that are plumbing, not configuration a person reviews: connector
 *  code and the schedule already shown as a sentence. Hidden from the view. */
export const HIDDEN_FIELDS = new Set(["expression", "body_type", "cron_expression", "timezone"])
