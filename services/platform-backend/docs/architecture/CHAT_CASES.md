# Chat Cases — Complete Catalog

The full list of everything a user can do through the RepKate chat, and exactly how each
case should be handled. This is the working spec for the conversation layer + composer.

Companion to `CHAT_ENGINE_HARDENING_PLAN.md` (the spine) and `COMPOSER_HARDENING_PLAN.md`
(the authoring graph). This file owns user-visible case behavior. The canonical authoring
contracts live in `CHAT_CASE_WORKFLOW_AUTHORING.md`; the two hardening plans own delivery
mechanics and sequencing.

---

## The one rule (why this catalog is shaped the way it is)

> **Interpret intent exactly once, into a typed atomic plan. After that, only execute
> deterministically or fill a bounded slot — never re-interpret.**

This is what Zapier / Pipedream / Lovable all do and what we don't yet. Our bugs
(`reply_hello` shipping unconditionally, retry calling update_schedule, add_step→null-id)
all come from the *same* place: a second model re-deriving intent from a lossy prose
string instead of honoring a typed structure the first model already produced.

The target flow for every mutating case:

```text
NL -> LLM #1 interprets ONCE -> WorkflowAuthoringPlan.operations[]
                                      |
                                      v
                           PREFLIGHT + MutationCompiler
                                      |
                       +--------------+--------------+
                       |                             |
                missing / blocked                 resolved
                       |                             |
                       v                             v
                 ASK (persist plan)       EXECUTE (D/F on candidate)
                                                     |
                                                     v
                                      validate once -> save one version
```

One user message creates one plan and one operation-ledger record. The plan may contain
multiple ordered operations. Existing steps use stable IDs; newly inserted steps use
plan-local keys that are resolved before persistence. See
`CHAT_CASE_WORKFLOW_AUTHORING.md` for the canonical contracts.

---

## Legend — the `Path` column

| Code | Meaning | LLM involvement |
|------|---------|-----------------|
| **Q**  | Read-only query. No job, no version. | Answer directly (LLM #1 only). |
| **D**  | Deterministic mutator (`workflow_refiner`). | None. Pure code. |
| **F**  | LLM **slot-fill** — boxed. Gets the typed plan + candidate doc; may fill only named slots for the compiler-derived affected steps (capability pick / map.v1 wiring / `when` tree). | Bounded — cannot change operations or unrelated steps. |
| **C**  | Full compose — build a whole draft from scratch. | Open, but single-pass, catalog-constrained. |
| **L**  | Lifecycle action (publish/run/pause…) via existing action API. | None (approval-gated where noted). |

`Status`: ✅ built · 🟡 partial · ⬜ not built.

---

## 1. Query / discovery (no job)

| ID | User says | Command | Path | Behavior | Status |
|----|-----------|---------|------|----------|--------|
| Q1 | "What can you do?" | `DISCOVER` | Q | Contextual: what this workflow uses, what's connected, what's still needed — not a generic list. | 🟡 |
| Q2 | "Do you support WhatsApp?" | `CAPABILITY_QUERY` | Q | Read-only catalog check. "Available / needs connection / not enabled." No draft change. | 🟡 |
| Q3 | "Can you add a Slack step?" | `CAPABILITY_QUERY` (action-leaning) | Q→F | Dry-run capability check; offer to prepare the change, do **not** apply automatically. | 🟡 |
| Q4 | "Explain step 3 / why did this fail?" | `EXPLAIN` | Q | Summarize returned data only. Never invent status. | ✅ |
| Q5 | "hi" / greeting / small talk | — | Q | Answer directly. No tool. (Typing bubble must show — see FE fix.) | ✅ |
| Q6 | "How do workflows work?" | `EXPLAIN` | Q | Answer; a how-question is not a build request. | ✅ |

---

## 2. Create

| ID | User says | Command | Path | Preflight | On missing | Status |
|----|-----------|---------|------|-----------|------------|--------|
| C1 | "Create a workflow that sends a daily Slack message at 7am" | `CREATE_WORKFLOW` | C | trigger resolvable? capabilities available? | scheduled run-values → collected in the structured scheduled-input card, never re-asked in prose | ✅ |
| C2 | "Build me a GST filing workflow" (template) | `CREATE_WORKFLOW(template_id)` | template→D | template resolves? | fall through to compose if unknown template | ✅ |

**Trigger-first rule (borrowed from Zapier/Pipedream):** a create should pin the trigger
kind up front (schedule vs message/webhook vs manual). This structurally prevents the
`reply_hello` class — you can't later ask for "if the incoming message…" logic on a
schedule trigger, because the trigger was chosen explicitly. ⬜ (today the trigger is
inferred, which is the root of case K3 below).

---

## 3. Structural edits — deterministic (leave these alone; they already work)

| ID | User says | Command | Path | On missing / bad target | Status |
|----|-----------|---------|------|-------------------------|--------|
| S1 | "Rename this workflow to X" / "rename step Y to Z" | `RENAME` | D | ask which step; reject unchanged | ✅ |
| S2 | "Move the approval before the Slack step" | `MOVE_STEP` | D | ask anchor; **reject if it breaks a `{$ref}`** (dependency post-check) | ✅ |
| S3 | "Set the channel to #finance" (literal value) | `UPDATE_STEP` (literal) | D | ask param; reject unchanged | ✅ |
| S4 | "Run it every day at 7pm" / "remove the schedule" | `SET_SCHEDULE` | D | no-op if already set (→ `no_change`, not an error) | ✅ |
| S5 | "Add an input called customer_email" | `EDIT_INPUTS` | D | ask add/remove + name | ✅ |
| S6 | "Remove the Slack step" (no dependents) | `REMOVE_STEP` | D/F | if dependents exist → S7 | ✅ |

---

## 4. Semantic edits — LLM slot-fill (boxed)

These genuinely need the model (capability choice, `{$ref}` wiring) — but boxed: the op is
already decided, the model fills slots only.

| ID | User says | Command | Path | Preflight | On missing | Status |
|----|-----------|---------|------|-----------|------------|--------|
| E1 | "Add a Slack message after approval" (self-contained) | `ADD_STEP` | F | capability available? connected? | ask channel/text if required-but-missing | ✅ |
| E2 | "Add a step that summarizes the deals from step 2" (consumes upstream) | `ADD_STEP` + wire | F | does step 2 produce that output? | ask which field if ambiguous | ✅ |
| E3 | "Have step 4 use the email from step 1" (wiring only) | `CONNECT_STEPS` | F | both steps exist? output type fits? | ask which field | ⬜ |
| E4 | "Change the Slack step to send an email instead" | `REPLACE_STEP` (preserve ID/position) | D+F | email cap available? input/output schemas compatible? | ask new required params or downstream remap | ⬜ |
| E5 | "Add analysis before Slack and send the analysis to Slack" | atomic `INSERT_STEP` + `CONNECT_STEPS` | D+F | local refs resolve? affected consumers assignable? | ask only if the intended source field is ambiguous | ⬜ |
| E6 | "Save this email object as a spreadsheet row" | insert explicit `transform.jsonata@v1` + wire | D+F | direct mapping impossible? transform output assignable? | ask for missing transformation intent/schema | ⬜ |
| S7 | "Remove step 2" **when steps depend on it** | `REMOVE_STEP` (dependents) | F | derive affected consumers | **ask: rewire / remove dependents too / cancel** (never silently orphan a `{$ref}`) | 🟡 guard built; repair pending |
| E7 | "Improve the error handling across the workflow" (cross-cutting) | `REFINE` | C | — | whole-doc pass; case-11, genuinely broad only | ✅ |

---

## 5. Conditions & logic — the bug class (highest priority to fix)

The `when` / `routes` cases. **Must** be carried as typed data from LLM #1, never as prose.

| ID | User says | Command | Path | Preflight (the load-bearing check) | On failure | Status |
|----|-----------|---------|------|-------------------------------------|------------|--------|
| K1 | "Only notify for high-value deals" | `ADD_STEP` + `when` | F | is "high-value" a concrete threshold? | ask "what amount counts as high-value?" — never invent `equals:"high"` | ✅ (guard + prompt) |
| K2 | "Reply hello only if the message contains hello" (message trigger) | `ADD_STEP` + `when` | F | does a trigger/step produce `message`? | build `when:{contains:[trigger.msg,"hello"]}` | ✅ |
| K3 | Same as K2 but the workflow is **schedule-triggered** | `ADD_STEP` + `when` | F | **does anything produce `message`? → NO** | **STOP + ask**: "this runs on a schedule, there's no incoming message — switch the trigger to Slack messages?" | 🟡 structural guard built; full lineage proof pending |
| K4 | "Skip weekends" / "unless it's a holiday" | `ADD_STEP` + `when` | F | is the gating data available? | ask for the source if missing | ✅ |
| K5 | "If approved do X, else do Y" (branch) | `ADD_STEP` `logic.condition` + `routes` | F | both branch targets exist? | build `routes:{true:[...],false:[...]}` | ✅ |

**Rule:** any intent containing *only / if / when / unless / skip / reply-if / respond-when*
MUST end up with a real `when` or `routes`. A step emitted for a conditional intent with
`when:null AND routes:null` is **wrong** even though it is schema-valid. The validator can't
catch it (an unconditional send is legal) — so the guard is at **interpret + preflight**,
before the second interpretation, not after.

---

## 6. Lifecycle

| ID | User says | Command | Path | Preflight | Status |
|----|-----------|---------|------|-----------|--------|
| L1 | "Test it" / "try it with sample data" | `TEST` | L | draft valid? | ⬜ **(Zapier/Pipedream make this mandatory before publish — our biggest missing safety net)** |
| L2 | "Publish it" | `PUBLISH_WORKFLOW(expected_version_id)` | L (approval) | draft current? valid? connections ready? tests passed? | 🟡 |
| L3 | "Run it now" | `RUN_WORKFLOW` | L | published? inputs supplied? | ✅ |
| L4 | "Pause / activate this workflow" | `PAUSE` / `ACTIVATE` | L | — | ✅ |

**Publish protection:** publish the **exact reviewed version**. If a newer draft exists,
return `blocked`, never auto-deploy the unreviewed one. (`expected_version_id` pins it.)

---

## 7. Control turns (meaning comes from a persisted operation, NOT from re-prompting)

| ID | User says | Command | Path | Behavior | Status |
|----|-----------|---------|------|----------|--------|
| T1 | "Continue" | `RESUME_OPERATION` | — | Resolve the persisted pending op; fill its waiting field / recheck connection / retry from checkpoint. **Nothing pending → say so honestly.** | 🟡 |
| T2 | "Retry" (after a failure) | `RETRY_OPERATION` | L | Re-run the *failed job with its original inputs* — structured endpoint, **not** free-text re-interpreted (that was the update_schedule bug). | ✅ |
| T3 | "Cancel" | `CANCEL_OPERATION` | L | Cancel the in-flight op. | 🟡 |
| T4 | "Undo that" | `ROLLBACK` | D | Revert to the previous immutable version (no model). | ⬜ |
| T5 | User answers a clarifying question | resume the SAME command | — | Fold the answer into the original typed command and re-run that tool. **Never** switch to `edit_workflow` with an invented id (that was the null-id bug). | ✅ |

**Anti-pattern (all three shipped bugs live here):** interpreting a control word by
re-sending chat history to the LLM and hoping it re-derives what's pending. The backend
must *know* what's pending from a persisted operation record.

---

## 8. HITL (human-in-the-loop) — routing A vs B

| ID | Case | Layer | Behavior | Status |
|----|------|-------|----------|--------|
| H1 | Approve an edit / publish (preview shown) | A (in-turn, deferred tool) | Platform approval card; no second prose confirmation. | ✅ |
| H2 | Quick single-field clarification | A | Agent asks, retries the same tool with the answer. | ✅ |
| H3 | Connect an account (`connect_ref`) | B (durable, may take days) | Pause op → connection UI → resume on connect. | 🟡 |
| H4 | OTP / mid-run input | B (durable + short TTL) | Job awaiting_input; resume on answer. | 🟡 |
| H5 | Clarify inside a running durable job | B | Job already awaiting_input; answer resumes it. | ✅ |

---

## 9. Outcome catalog (every mutation returns ONE of these — never "Something went wrong")

| Outcome | When | Suggested chips |
|---------|------|-----------------|
| `draft_ready` | edit applied, new version saved | "Test it", "Publish", "Change something else" |
| `clarification_required` | a required field / threshold / target is unknown | the question's own options |
| `connection_required` | capability needs an unconnected account | "Connect <provider>" |
| `capability_unavailable` | provider/action not in catalog | supported alternatives |
| `validation_failed` | patch produced an invalid doc | "Show the error", "Fix it for me" |
| `no_change` | benign no-op (value already set) | "Publish it", "Change something else" |
| `system_failure` | unexpected infra error only | "Retry" |

Expected outcomes are **return values, not exceptions.** `raise` = real bug only.

---

## 10. Preflight checks (deterministic, run before any job)

Run for every mutating plan, in order; first failure returns its outcome immediately:

1. Capability exists in the catalog? → else `capability_unavailable`
2. Connection type supported / account connected? → else `connection_required`
3. Every existing target/anchor resolves to an exact step ID; every local key is unique? → else `clarification_required`
4. Base version still current (no concurrent edit)? → else `validation_failed` (stale)
5. **For conditional intents:** does any trigger/step produce the data the `when` tests? → else `clarification_required` (**the K3 fix**)
6. Resolve local keys, derive affected consumers, and apply the complete plan to a candidate.
7. Required params known and every source path/type/order assignable? → else `clarification_required`
8. No local key or unresolved binding remains before SaveDraft.

---

## 11. What's built vs. what closes the gap

**Already right (preserve):** deterministic structural mutators (§3), outcome union (§9),
structured retry (T2), answer-resumes-same-tool (T5), immutable versions, and the
remove-with-dependents fail-fast guard. Dependent repair is not yet built.

**The gap, ranked by impact (from the Zapier/Pipedream comparison):**

1. 🟡 **Constrain the composer surface** — typed command in, boxed slot-fill out (§4/§5).
   `AddStepArgs` now carries `capability_ref` + `when` as structured data. Composer still selects
   capability when `capability_ref` is None. (2026-07-20)
2. ⬜ **Mandatory test-before-publish** (L1) — the machine, not the user, catches
   wrong-but-valid output.
3. 🟡 **Typed authoring handoff** — `add_step` carries `when` + capability as data, but
   production still uses a singular intent and prose embedding in part of the composer.
4. ⬜ **Trigger-first create** (§2) — prevents K3 structurally.
5. 🟡 **Preflight check #5** (§10) — current guards validate supported reference shape;
   trigger/upstream availability and branch-sensitive lineage remain pending.
6. 🟡 **Tighter validation** — conditional-drop guards are built; complete path/type/order
   validation for replacement and compound remapping remains pending.
7. ✅ **Duplicate confirmation** — `check_adjacent_duplicate` + handler confirmation on add,
   `check_destructive_remove` on delete. (2026-07-20)
8. ⬜ **Atomic authoring plan** — `operations[]`, local step keys, deterministic ID rewrite,
   and one candidate/save boundary.
9. ⬜ **Replacement + compound remapping** — preserve logical step ID, derive affected
   consumers, scope the mapper to that set, and insert explicit transform steps when needed.

**Current stopgaps (belt-and-suspenders, not load-bearing after the above):** strengthened
`propose_step.md` prompt + the deterministic backstop guard in `llm_composer.propose_step`
that refuses to append an unconditional step for a conditional intent.
