# Chat Case Eval — Authoring Intent Contracts

This document records two evaluators:

- `run.py` measures the currently implemented singular `TypedCommand` handoff.
- `run_authoring_plan.py` measures the target atomic `WorkflowAuthoringPlan.operations[]`
  contract before its production mutation compiler is built.

Both measure the same risky assumption: can the chat model turn a user message into
structured data that carries conditions and mappings instead of dropping them into prose?

The atomic-plan evaluator supplies the relevant capability input/output contracts per case.
Without those schemas, a model cannot be fairly scored for omitting an unknown required
field or for choosing a direct reference versus an explicit transformer.

For direct mappings, the evaluator accepts either `ConnectSteps` or an
`UpdateStepParams` typed `Ref` binding. They are equivalent authoring representations and
the mutation compiler normalizes both into the target consumer parameter before persistence.

## Setup

```
scripts/eval/
├── run.py                    # Eval runner (model, effort, fallback all env-driven)
├── typed_command_cases.py    # 87-case dataset spanning every authoring case
├── run_authoring_plan.py      # Target atomic-plan evaluator
├── authoring_plan_cases.py    # Atomic-plan cases: IDs, compound edits, mappings
└── run_tool_selection.py     # Tool-selection variant (model chooses among 16 tools)
```

**Run:**
```bash
EVAL_MODEL=gpt-5-mini EVAL_REASONING_EFFORT=low uv run python -m scripts.eval.run
USE_SYSTEM_MD=1                                                     # + production system prompt
EVAL_REASONING_EFFORT=low                                           # reasoning effort
EVAL_FALLBACK=0                                                     # disable retry fallback

# Target design evaluator (atomic plan; does not exercise product mutation code yet)
EVAL_MODEL=gpt-5-mini EVAL_REASONING_EFFORT=low \
  uv run python -m scripts.eval.run_authoring_plan
```

## Architecture

The eval uses a **discriminated union** (`TypedCommand`) — 7 mutually exclusive outcomes
tagged by `kind`. This structurally prevents "everything null" — the model must commit to
exactly one outcome:

```
ActionCommand | AnswerToPending | Clarification | Unbuildable | Blocked |
NeedsConfirmation | Duplicate
```

The model is a bare `pydantic_ai` agent with `output_type=TypedCommand` — no tools, no
conversation context. This tests the raw ability to classify messages.

## Dataset

87 hand-written cases covering:

| Category | Count | Examples |
|---|---|---|
| Create / structural ops | 8 | Create workflow, rename, move, schedule, remove |
| Semantic add (plain) | 5 | Add self-contained step, remap capability |
| Conditions (the bug class) | 10 | Simple, compound AND/OR, nested, cross-field, temporal |
| HITL / control | 8 | Approve publish, reject edit, revert, correction |
| Vague / ambiguous | 4 | Vague question, vague answer, ambiguous target |
| Blockers / gate relay | 12 | Permission denied, duplicate, in_progress, gate-ok |
| Multi-intent / messy | 10 | Mixed valid+invalid, contradictory, typo-ridden |
| Connector generalization | 8 | Same patterns with HubSpot/Notion/Gmail/Sheets swapped |
| Context-length degradation | 6 | 10-turn conversation prefix before test message |

## Results

### Full model sweep (87 cases, `reasoning_effort=low`)

| Model | Score | Cost/case | Cost/day @ 1K | Notes |
|---|---|---|---|---|
| gpt-4o-mini | 73% | — | — | Cannot gate-relay (3/8). Eliminated. |
| **gpt-5-mini** | **90-93%** | **$0.0005** | **$0.54** | Best performer. Zero condition-dropped. |
| gpt-5-mini + system.md | 91% | $0.0007 | $0.75 | System prompt slightly reduces accuracy |
| gpt-5.4-mini | 78-83% | $0.0006 | $0.59 | Surprisingly worse. Older model version? |
| gpt-5.5 | ~70% (sample) | ~$0.015 | ~$15 | Worse + 30x cost. Not recommended. |

### Key finding

**A condition is NEVER dropped once the model commits to `add_step`.** The `reply_hello`-class
bug does not reproduce with a typed command. This holds across every model tested.

### Reasoning effort (gpt-5-mini specific)

`reasoning_effort=low` is the optimal setting. Default effort gives 82-89%, `low` gives
90-93%. Higher efforts (medium, high) cause the model to "overthink" into blank answers.

### Tool-selection variant

gpt-4o-mini achieves **100% tool-call rate** (never replies textually) but **drops every
structured field** — `when` is null on all conditional cases. The structured-output
discipline from `output_type=TypedCommand` does not carry over to loose tool args. This
validates the discriminated-union approach: the tool's output type MUST be the union,
not loose params.

### The infer-vs-gate proof

The same permission/duplicate/connection/in-progress situations were tested two ways:
- Asking the model to infer state → fails reliably
- Feeding a deterministic gate's verdict for the model to relay → passes 7-8/8

**Conclusion:** Permissions, duplicate detection, in-flight status, and data-availability
are never the model's job. A deterministic preflight/gate owns them, the model only relays
the verdict. This is required regardless of which chat model ships.

### Remaining failures (gpt-5-mini, 93% run)

| Case | Failure | Production guard |
|---|---|---|
| D1, CONN4, CTX3 | Duplicate confirmation missed | `check_adjacent_duplicate` catches |
| P1 | Polite fluff → op=None | Safe — returns clarification |
| CONN6 | Unsupported cap → op=None | Safe — returns clarification |
| MX3 | Cross-workflow → wrong commit | Rare, `ask_ok` allows rephrase |
| Y2 | Self-contradiction | 1/87, safe failure |

### Confidence calibration

LLM self-reported confidence is poorly calibrated. `high` confidence actions are 95% correct,
but the model reports `high` on nearly all outputs. Not useful as a gate signal.

## Token usage

| Config | Input tokens (87 calls) | Cost |
|---|---|---|
| gpt-5-mini, reasoning=low | 197k | $0.025 |
| + system.md | 389k | $0.049 |
| Output tokens | ~22k | $0.022 |

Full eval run: **$0.05** (gpt-5-mini). Not worth optimizing.

## Future improvements (known gaps)

- **Single-shot, no variance** — 87 cases, one run each. 3-run averaging would reduce noise.
- **No temperature/seed control** — non-determinism erodes reproducibility.
- **No failure taxonomy** — failures are just PASS/FAIL. Bucketing by category would help.
- **No adversarial cases** — prompt injection, Unicode, empty message, non-English missing.
- **pydantic-ai doesn't support prompt caching** — system_prompt approach drops 5-7% quality
  with gpt-5-mini. In production, raw OpenAI API with prompt caching would work.
