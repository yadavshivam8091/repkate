# Chat Cases v2 — every scenario, from first principles

Givens, and nothing else assumed:

1. **Capabilities are fixed.** Each has an input schema, an output schema,
   requirements (credentials), and a connection type.
2. **The artifact is one workflow JSON**, and every producing path ends the same
   way: that document saved as a draft.

This file enumerates WHAT can happen in the chat. It deliberately says nothing
about HOW (agents, prompts, pipelines) — that decision comes after this list is
agreed. Supersedes `CHAT_CASES.md`, which mixed cases with the old architecture.

Each row: what the user does → what must happen → **the decision the case forces**
(the reason it's on the list — cases that force no decision are collapsed).

---

## The shape of the space

Nine ways in, one artifact out:

```
PRODUCERS (end in a saved draft)          NON-PRODUCERS (never touch the doc)
  chat prose            template click      questions        publish / run
  "suggest for me"      voice (later)       capability asks  chit-chat
  video/record (later)  add/delete/replace/modify on an existing doc
```

Voice, video and "suggest" are **entry adapters** — after their first step they
become ordinary creates. Template is a **source variant** — the document exists,
only values are missing. Add/delete/replace are edits. So the space is smaller
than it looks: ~6 real families, and every family shares the same conversation
mechanics (family K) and failure modes (family M).

---

## A — Create from prose (nothing bound)

| ID | User says | Must happen | Forces |
|----|-----------|-------------|--------|
| A1 | "Every weekday 9am read unread Gmail, post subjects to #ops" — complete | plan the whole thing, no questions | when is a request complete enough to skip asking? |
| A2 | "build eway bill alert" — vague | ONE card with every open question | batching questions structurally, not by politeness |
| A3 | "read gmail, send to slack" — apps clear, values missing | plan + ask only the missing values | mixing plan and questions in one interaction |
| A4 | "post it to Discord" — app not in catalog | honest "not supported", name real alternatives | never substitute a different app silently |
| A5 | "…but only if the invoice is over 50k" | condition becomes real logic in the doc | conditions as data; vague threshold → ask (never invent) |
| A6 | "every Monday at 9" | schedule + timezone set without asking for tz | timezone is a known fact (browser), never a question |
| A7 | "when a new order arrives, …" | no webhooks exist → model as polling, say so | event-asks must be translated honestly, not promised |
| A8 | "build one for X and one for Y" | one session = one workflow; second is offered next | scope boundary of a session |
| A9 | "I run a kirana shop, what should I automate?" | recommend: existing templates first, else propose a plan | suggestion = read + recommend, produces nothing until accepted |
| A10 | user accepts a suggestion | flows into template setup (B) or create (A1–A3) | suggestion is a router, not a builder |

## B — Create from template (template bound, nothing saved)

| ID | User says | Must happen | Forces |
|----|-----------|-------------|--------|
| B1 | "Set up the X template" | ask its declared inputs — all, once, one card | questions are READ from the template, not invented |
| B2 | "set it up — the group is HR" | take the given value, ask only the rest | never re-ask what was just said |
| B3 | (all inputs already have values) | save as written, zero questions | an empty question list is a valid state |
| B4 | "set it up, but email instead of WhatsApp" | setup completes; the change is a follow-up edit | template turn must not restructure — worst case is template-as-written |
| B5 | "what does this template do?" | answer; setup does not start | a question in template scope never mutates |
| B6 | template needs an unconnected account | connect card alongside the input questions | connections never block a draft save |
| B7 | template references a capability that doesn't exist | honest refusal naming the gap (or degraded setup if the rest stands) | broken template ≠ silent substitute (the ActiveCampaign bug) |
| B8 | "actually forget it, build me Y instead" | template abandoned, ordinary create begins | explicit scope switch, never a quiet blend |
| B9 | user answered some inputs yesterday, returns today | previously answered values still filled | answers persist on the document, not in chat memory |

## C — Create via voice (later)

| ID | Case | Must happen | Forces |
|----|------|-------------|--------|
| C1 | voice note describes the workflow | transcribe → behave exactly as A1–A3 | voice is an input adapter, zero new pipeline |
| C2 | transcription uncertain | confirm what was heard before planning | cheap confirmation gate at the adapter, not downstream |

## D — Create via video / screen recording (later)

| ID | Case | Must happen | Forces |
|----|------|-------------|--------|
| D1 | video of a manual process | extract candidate steps → confirm low-confidence ones → then as A | extraction confidence drives what gets asked |
| D2 | video + prose ("do this, but send the result to my CA") | extracted steps + the prose delta in one plan | merging two sources into one plan |
| D3 | extraction fails / ambiguous | ask, with what WAS understood shown | partial understanding is shown, not hidden |

## E — Edit: structure (a document is bound)

| ID | User says | Must happen | Forces |
|----|-----------|-------------|--------|
| E1 | "add a Slack message at the end / after step 2" | one step added at the named position, rest untouched | position grammar: start/end/before/after |
| E2 | "add a step that summarizes the emails from step 1" | new step added AND wired to step 1's output | wiring against the producer's real output schema |
| E3 | "remove the log step" (nothing reads it) | removed, done | — |
| E4 | "remove step 2" (steps depend on it) | STOP: rewire / remove dependents too / cancel | never silently orphan a reference |
| E5 | "send it by email instead of Slack" | replace in place: **same step id**, new capability, params remapped | id preservation so downstream refs survive |
| E6 | "move the approval before the Slack step" | reorder; refs must still point upstream | order = execution order; a move can break wiring |
| E7 | "connect step 2's output to step 4's message" | rewire one field | field-level wiring as a first-class edit |
| E8 | "add a summarize step between read and send; slack sends the summary" | insert + rewire the consumer, atomically | multi-op atomicity — all or nothing |

## F — Edit: values & metadata

| ID | User says | Must happen | Forces |
|----|-----------|-------------|--------|
| F1 | "change the channel to #finance" | one literal updated | cheapest edit — must not cost a ceremony |
| F2 | "rename the Slack step to Notify Sales" | display name only; id never changes | rename ≠ re-identify |
| F3 | "rename the workflow to Daily Digest" | workflow name | — |
| F4 | "add an input for customer email" / "remove it" | declared inputs edited | — |
| F5 | "run it daily at 7 / stop the schedule" | schedule set or cleared, tz from browser | clearing is a valid target state |
| F6 | "the team group is HR Celebrations" (saved template workflow) | declared input gets its value | template blanks stay fillable after save |
| F7 | "make the threshold 10k instead of 5k" | condition value updated in place | editing logic values without touching logic shape |

## G — Edit: conditions & branches

| ID | User says | Must happen | Forces |
|----|-----------|-------------|--------|
| G1 | "only send it if the mail is urgent" | condition added; the send now gated | conditional intent MUST produce a real condition — unconditional output is wrong even though schema-valid |
| G2 | "if approved do X, otherwise Y" | branch with both arms pointed | then/else wiring |
| G3 | "if the incoming message says hello…" on a **schedule-triggered** workflow | STOP: nothing produces a message — offer to change the trigger | data-availability check BEFORE building (the classic shipped bug) |
| G4 | "only for high-value deals" | ask what high-value means | thresholds are asked, never invented |
| G5 | "always send it" (condition exists) | condition removed | logic removal is an edit too |

## H — Edit: cross-cutting

| ID | User says | Must happen | Forces |
|----|-----------|-------------|--------|
| H1 | "make all the messages more formal" | every message-bearing step revised, nothing else | the one genuinely whole-document edit |
| H2 | "rename X, delete Y, and add Z" in one message | ordered plan, applied atomically | one message = one plan, N operations |

## I — Questions (never mutate — no exceptions)

| ID | User asks | Must happen | Forces |
|----|-----------|-------------|--------|
| I1 | "what does step 2 do?" | answer from the document | — |
| I2 | "does it run on weekends?" / "is it live?" | answer from doc/state | must not set a schedule to make the answer true |
| I3 | "how many workflows do I have?" | answer from account | — |
| I4 | "why did yesterday's run fail?" | answer from run data, never invented | status comes from records only |
| I5 | "do you support Tally? what can it do?" | catalog answer: available / needs connection / not supported | capability Q&A is read-only |
| I6 | "what GST templates do you have?" | list from template library | — |
| I7 | "can you send it by email instead?" | ASK: "want me to change it, or asking if it's possible?" | the one irreducible ask-vs-edit judgement |
| I8 | "how do workflows work here?" | explain; a how-question is not a build request | — |

## J — Lifecycle (no document mutation)

| ID | User says | Must happen | Forces |
|----|-----------|-------------|--------|
| J1 | "publish it" | card with the button; assistant never claims it published | publish is the user's click, on live data |
| J2 | "run it now" | run card (published?) | — |
| J3 | "publish" with nothing built | honest "there's nothing to publish yet" | never a generic "Done." |
| J4 | "pause it" / "turn it back on" | lifecycle action | — |
| J5 | "test it with sample data" | dry-run before publish | the biggest missing safety net (Zapier/Pipedream make it mandatory) |
| J6 | "undo that" / "go back to the previous version" | revert to prior immutable version, no model | versions are the undo stack |

## K — Conversation mechanics (every producing family inherits ALL of these)

| ID | Case | Must happen | Forces |
|----|------|-------------|--------|
| K1 | user answers via the card | values arrive **structured** `{key: value}`, resume exactly where left off | the transport must not flatten answers to prose (the key-drift bug) |
| K2 | user types free text while a card is pending | supersede the card; if the text WAS an answer, re-ask only what's still missing | transport decides answer-vs-new, not the model |
| K3 | answers 2 of 3 questions | apply the 2, re-ask only the 1 | partial progress is kept |
| K4 | answer is unusable ("the usual one") | re-ask that one, specifically | targeted re-ask, not the whole card again |
| K5 | barge-in: "forget it, do X instead" | pending work superseded; history kept | abandoned branches stay in the trace |
| K6 | "yes" / "go ahead" to a shown plan | apply THAT plan verbatim | confirmation applies what was shown — never re-derived |
| K7 | "no — change the channel first" to a shown plan | plan adjusted, re-shown | plans are editable before execution |
| K8 | "actually revert what you just did" | previous version restored (=J6) | — |
| K9 | closes the tab mid-setup, returns tomorrow | conversation resumes with everything intact | suspend/resume is durable, not in-memory |
| K10 | "continue" / "retry" / "cancel" | resolved from persisted state; nothing pending → say so honestly | control words never go back through interpretation |
| K11 | sends the identical request twice | second is a no-op or a confirm — not a duplicate step | idempotency per message |

## L — Connections & credentials

| ID | Case | Must happen | Forces |
|----|------|-------------|--------|
| L1 | plan uses an unconnected provider | connect card; **draft still saves** | connection gates publish, never the draft |
| L2 | user connects mid-conversation | flow resumes; card resolves | durable wait (may take days) |
| L3 | browser-portal credentials (GST login) | collected at provision/publish, not during authoring | requirement's `resolve_at` honored |

## M — Failure modes (every family can land here)

| ID | Case | Must happen | Forces |
|----|------|-------------|--------|
| M1 | capability doesn't exist | plain "can't — here's what I can do" | one honest message, no retry loop, no substitute |
| M2 | result fails validation | exact reason, **nothing saved** | the 40-call restating loop must be impossible |
| M3 | the turn crashes | turn still ENDS with a message; session not stuck | a failed turn must release its claim |
| M4 | user asks for something the system can't build (yet) | say so and stop; suggest the nearest supported shape | honesty over half-builds |
| M5 | work exceeds its budget | report what's done / not done / stuck on what | bounded effort, honest partial |

---

## Counts and the observation that matters

~65 cases, but only **6 real families of work**:

| family | cases | producing? |
|---|---|---|
| create (prose/voice/video/suggest all funnel here) | A+C+D, 15 | yes |
| template setup | B, 9 | yes |
| edit (structure/values/logic/cross-cut) | E+F+G+H, 22 | yes |
| questions | I, 8 | no |
| lifecycle | J, 6 | no |
| mechanics + connections + failures | K+L+M, 19 | cross-cutting |

Every producing family ends in the identical final step: **validate → save one
draft version**. Every producing family inherits the identical mechanics (K) and
failures (M). The families differ ONLY in where their initial plan comes from.

That symmetry is the entire input to the "how" decision — which is deliberately
not made in this file.
