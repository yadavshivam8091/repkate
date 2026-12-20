"""Facts sheet — everything about a workflow that is derivable without a model."""


from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

#: Depth cap. Connector payloads nest shallowly; anything deeper is noise and a
#: runaway `$ref` cycle must not hang authoring.
MAX_DEPTH = 5

#: What a step's category implies for the app surface. Derivable, unlike salience.
AFFORDANCE_BY_CATEGORY = {
    "human": "approval",
    "logic": "control",
    "transform": "control",
    "artifact": "file",
    "browser": "data",
    "connector": "data",
    "mcp": "data",
    "ai_agent": "data",
    "agent": "data",
}


@dataclass(frozen=True)
class BindablePath:
    """One leaf a spec may bind to."""

    path: str
    type: str
    required: bool
    step_id: str
    #: The `…[]` prefix this leaf lives under, when it is inside a collection.
    #: Present means the step can fan out; absent means one value per run.
    array_root: str | None = None

    @property
    def in_collection(self) -> bool:
        return self.array_root is not None


@dataclass(frozen=True)
class StepFact:
    id: str
    capability_ref: str | None
    category: str | None
    provider: str | None
    #: "approval" | "control" | "file" | "data" | "delivery"
    affordance: str
    is_condition: bool
    outputs: tuple[BindablePath, ...]


@dataclass(frozen=True)
class EntityCandidate:
    """A plausible case entity. Ranked, never chosen — choosing is the model's."""

    source: str
    key: str
    score: int
    reason: str


@dataclass
class FactsSheet:
    workflow_id: str
    inputs: list[dict[str, Any]] = field(default_factory=list)
    steps: list[StepFact] = field(default_factory=list)
    entity_candidates: list[EntityCandidate] = field(default_factory=list)
    has_schedule: bool = False

    def bindable(self) -> list[BindablePath]:
        return [path for step in self.steps for path in step.outputs]

    def paths(self) -> set[str]:
        """Every legal bind target — what the validator checks a spec against."""
        return {path.path for path in self.bindable()}


def _resolve(schema: dict[str, Any], defs: dict[str, Any]) -> dict[str, Any]:
    """Follow a local `$ref`, and collapse `anyOf` to its non-null branch."""
    seen = 0
    while isinstance(schema, dict) and "$ref" in schema and seen < MAX_DEPTH:
        schema = defs.get(str(schema["$ref"]).rsplit("/", 1)[-1], {})
        seen += 1
    if isinstance(schema, dict) and "anyOf" in schema:
        real = [s for s in schema["anyOf"] if isinstance(s, dict) and s.get("type") != "null"]
        if real:
            return real[0]
    return schema if isinstance(schema, dict) else {}


def _type_of(schema: dict[str, Any]) -> str:
    if "anyOf" in schema:
        named = [
            s.get("type")
            for s in schema["anyOf"]
            if isinstance(s, dict) and s.get("type") and s.get("type") != "null"
        ]
        return str(named[0]) if named else "unknown"
    declared = schema.get("type")
    # JSON Schema allows `"type": ["string", "null"]`, which means the same thing
    # as anyOf. Stringifying the list made every union-typed output unbindable —
    # observed on `transform.jsonata.apply`, whose only output is a union.
    if isinstance(declared, list):
        named = [item for item in declared if item and item != "null"]
        return str(named[0]) if named else "unknown"
    return str(declared or "unknown")


def _walk(
    schema: dict[str, Any],
    prefix: str,
    defs: dict[str, Any],
    step_id: str,
    array_root: str | None,
    out: list[BindablePath],
    required: bool,
    depth: int = 0,
) -> None:
    if depth > MAX_DEPTH or not isinstance(schema, dict):
        return
    schema = _resolve(schema, defs)

    if schema.get("type") == "array":
        items = schema.get("items")
        if isinstance(items, dict):
            _walk(items, f"{prefix}[]", defs, step_id, f"{prefix}[]", out, required, depth + 1)
        return

    properties = schema.get("properties")
    if isinstance(properties, dict) and properties:
        needed = set(schema.get("required") or [])
        for name, child in properties.items():
            _walk(
                child if isinstance(child, dict) else {},
                f"{prefix}.{name}",
                defs,
                step_id,
                array_root,
                out,
                name in needed,
                depth + 1,
            )
        return

    # A leaf — but an object with no declared properties is UNDECLARED, not a
    # value. Offering it would hand the model a path that renders as
    # "[object Object]" and passes validation while showing nothing.
    if prefix and _type_of(schema) != "object":
        out.append(
            BindablePath(
                path=prefix,
                type=_type_of(schema),
                required=required,
                step_id=step_id,
                array_root=array_root,
            )
        )


def output_paths(step_id: str, output_schema: dict[str, Any]) -> list[BindablePath]:
    """Every bindable leaf under one step's declared output."""
    if not isinstance(output_schema, dict) or not output_schema:
        return []
    defs = output_schema.get("$defs") or output_schema.get("definitions") or {}
    out: list[BindablePath] = []
    _walk(output_schema, f"{step_id}.output", defs, step_id, None, out, required=False)
    # Deterministic order, and dedupe defensively — a schema can reach the same
    # leaf twice through $defs.
    unique = {path.path: path for path in out}
    return sorted(unique.values(), key=lambda path: path.path)


def _affordance(category: str | None, provider: str | None, has_file: bool) -> str:
    if has_file:
        return "file"
    if category == "connector" and provider and _is_notify(provider):
        return "delivery"
    return AFFORDANCE_BY_CATEGORY.get(category or "", "data")


#: Providers whose whole purpose is sending something outward. Their outputs are
#: receipts (a ts, a message id), not business facts — so they render as a
#: delivery chip rather than a column.
_NOTIFY_PROVIDERS = {"slack", "whatsapp", "microsoft_teams", "outlook", "gmail_send"}


def _is_notify(provider: str) -> bool:
    return provider.lower() in _NOTIFY_PROVIDERS


#: Field names that read like a stable identity on a collection item.
_KEY_NAMES = ("id", "key", "uid", "uuid", "number", "code", "email", "reference", "ref")


def entity_candidates(steps: list[StepFact]) -> list[EntityCandidate]:
    """Rank plausible case entities. Collections first — a step that emits a
    collection is the only place a per-item case can come from."""
    found: list[EntityCandidate] = []
    for step in steps:
        if step.affordance in {"control", "delivery"}:
            continue
        roots = {path.array_root for path in step.outputs if path.array_root}
        for root in sorted(r for r in roots if r):
            members = [path for path in step.outputs if path.array_root == root]
            for path in members:
                leaf = path.path.rsplit(".", 1)[-1].lower()
                if not any(leaf == name or leaf.endswith(f"_{name}") for name in _KEY_NAMES):
                    continue
                score = 40
                reason = [f"{leaf!r} on a collection item"]
                if path.required:
                    score += 30
                    reason.append("required")
                if leaf in {"id", "uuid", "uid"}:
                    score += 20
                    reason.append("identity-shaped name")
                if path.type == "string":
                    score += 10
                found.append(
                    EntityCandidate(
                        source=root,
                        key=path.path,
                        score=score,
                        reason=", ".join(reason),
                    )
                )
    return sorted(found, key=lambda candidate: (-candidate.score, candidate.key))


def build_facts_sheet(
    workflow_json: dict[str, Any],
    schema_by_ref: dict[str, dict[str, Any]],
    category_by_ref: dict[str, str] | None = None,
) -> FactsSheet:
    """Derive the sheet from a stored workflow plus catalog output schemas.

    `schema_by_ref` is the catalog's FULL output schema per capability — not the
    shallow `step.output` stamped at save time, which is a display summary and
    cannot describe collection items.
    """
    categories = category_by_ref or {}
    steps: list[StepFact] = []

    for raw in workflow_json.get("steps") or []:
        if not isinstance(raw, dict) or not raw.get("id"):
            continue
        ref = raw.get("capabilityRef") or raw.get("capability_ref")
        schema = schema_by_ref.get(ref or "", {})
        outputs = output_paths(str(raw["id"]), schema)
        category = raw.get("category") or categories.get(ref or "")
        provider = raw.get("provider")
        has_file = any(
            path.path.endswith((".artifact", ".file", ".path", ".download_url"))
            for path in outputs
        )
        steps.append(
            StepFact(
                id=str(raw["id"]),
                capability_ref=ref,
                category=category,
                provider=provider,
                affordance=_affordance(category, provider, has_file),
                is_condition=bool(raw.get("then") or raw.get("else"))
                or (ref or "").startswith("logic.condition"),
                outputs=tuple(outputs),
            )
        )

    return FactsSheet(
        workflow_id=str(workflow_json.get("workflowId") or ""),
        inputs=[i for i in (workflow_json.get("inputs") or []) if isinstance(i, dict)],
        steps=steps,
        entity_candidates=entity_candidates(steps),
        has_schedule=bool(workflow_json.get("triggers") or workflow_json.get("scheduler")),
    )
