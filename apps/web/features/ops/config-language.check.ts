/**
 * Proves the configuration view's phrasing: a reference resolves to the name a
 * person gave the step (not the id), a condition reads as a sentence, a failure
 * strategy reads as a sentence, and no phrasing leaks a raw token.
 *
 *   npx tsc features/ops/config-language.ts features/ops/config-language.check.ts \
 *     --outDir /tmp/cfg --module commonjs --target es2020 --moduleResolution node \
 *   && node /tmp/cfg/config-language.check.js
 */
import {
  conditionToWords,
  eventTriggerToWords,
  failureToWords,
  humanise,
  isRefToken,
  refToWords,
  valueWord,
  type NameContext,
} from "./config-language"

// A stand-in for one real template: the credit-check flow's names.
const ctx: NameContext = {
  stepName: (id) =>
    ({
      new_deal: "New deal appears",
      s_score: "Score the risk against your policy",
      s_release: "Hold or release this order",
    })[id] ?? humanise(id),
  inputLabel: (name) =>
    ({ report_to: "Who can hold or release a dispatch" })[name] ?? humanise(name),
}

let failed = 0
const eq = (got: unknown, want: unknown, msg: string) => {
  if (got !== want) {
    console.error(`FAIL ${msg}\n  got:  ${JSON.stringify(got)}\n  want: ${JSON.stringify(want)}`)
    failed += 1
  }
}

// humanise
eq(humanise("report_to"), "Report to", "humanise snake")
eq(humanise("oldest-overdue-days"), "Oldest overdue days", "humanise kebab")
eq(humanise(""), "", "humanise empty")

// refToWords — input ref → the setup label
eq(refToWords("{{$.inputs.report_to}}", ctx), "Setup: Who can hold or release a dispatch", "input ref")
// step-output ref → step name + field
eq(refToWords("{{$.steps.s_score.output.band}}", ctx), "Score the risk against your policy → Band", "step field ref")
// whole-result ref (no field) → just the step name; trigger id resolves too
eq(refToWords("{{$.steps.new_deal.output.result}}", ctx), "New deal appears → Result", "trigger result ref")
eq(refToWords("{{$.steps.new_deal.output}}", ctx), "New deal appears", "whole output ref")
// a bare `when.ref` (no braces) resolves the same way
eq(refToWords("steps.s_release.output.approved", ctx), "Hold or release this order → Approved", "bare when.ref")
// an unknown step falls back to a humanised id, never crashes
eq(refToWords("{{$.steps.s_unknown.output.x}}", ctx), "S unknown → X", "unknown step fallback")

// valueWord
eq(valueWord(true), "Yes", "value true")
eq(valueWord(false), "No", "value false")

// conditionToWords
eq(
  conditionToWords({ ref: "steps.s_release.output.approved", equals: true }, ctx),
  "Only when “Hold or release this order → Approved” is Yes",
  "condition equals true",
)
eq(conditionToWords({ and: [] }, ctx), "Only in certain cases", "condition tree")
eq(conditionToWords(null, ctx), null, "condition none")

// failureToWords
eq(
  failureToWords({ strategy: "fail", notify: true }),
  "If this step can’t run, the automation stops here. You’re notified.",
  "failure fail+notify",
)
eq(failureToWords({ strategy: "skip", notify: false }), "If this step can’t run, skip it and carry on.", "failure skip")
eq(failureToWords({}), null, "failure no strategy")

// eventTriggerToWords
eq(eventTriggerToWords("connector.hubspot.new-deal"), "Starts when new deal in Hubspot.", "event trigger")

// isRefToken
eq(isRefToken("{{$.inputs.x}}"), true, "isRef whole")
eq(isRefToken("hello {{$.inputs.x}}"), false, "isRef mixed")

// No phrasing may leak a raw token.
const outputs = [
  refToWords("{{$.steps.s_score.output.band}}", ctx),
  conditionToWords({ ref: "steps.s_release.output.approved", equals: false }, ctx) ?? "",
  eventTriggerToWords("connector.hubspot.new-deal"),
]
for (const text of outputs) {
  if (text.includes("{{") || text.includes("$.")) {
    console.error(`FAIL leaked a token: ${text}`)
    failed += 1
  }
}

if (failed) {
  console.error(`\n${failed} check(s) failed.`)
  process.exit(1)
}
console.log("config-language: all checks passed")
