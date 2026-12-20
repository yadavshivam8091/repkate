# plan-v1-vectors

Worked examples that pin down plan.v1 semantics. **Both implementations read these
same files**: the Java engine here, and the backend's Python compiler/preview.

They exist because there is no shared code between the two — repkate-core is gone,
the compiler runs at publish in Python, the executor runs in Java. Without a shared
fixture set, nothing stops the two from quietly disagreeing about whether `70` equals
`70.0`, or what a reference to a step that never ran means. That disagreement would
surface as a workflow taking the wrong branch in production, not as a failing test.

Every case here pins a decision where the two languages could plausibly differ:
numeric coercion across JSON types, missing references, `$.` prefix handling, `any`
from a rejoin, empty/absent distinctions, strict-type errors.

## Files

```
conditionals.json   (state, conditional tree) -> satisfied
tokens.json         (state, input map)        -> resolved input
conditions.json     (left, operator, right)   -> passed | error
```

## Ownership

Drafted here alongside the evaluator. **They move to `repkate-platform-backend`
once its compiler exists** — the compiler owns the semantics, and this repo syncs a
copy with CI failing on drift. Until then, this directory is the working
specification of plan.v1 semantics.

Adding a case is how you change the contract: write the case, make both sides pass.
