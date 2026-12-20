"""Shared map.v1 edge validator (D9) over a flat lowered op list."""


from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator
from pydantic import BaseModel, ConfigDict, Field

from .artifact import is_artifact_schema
from .assignability import deref, is_assignable
from .condition import OPERATORS, UNARY
from .model import (
    Coalesce,
    MappingSyntaxError,
    Ref,
    Template,
    When,
    WhenLeaf,
    WhenSyntaxError,
    classify,
    implies,
    parse_when,
    validate_output_values,
    when_leaves,
)
from .paths import PROJECT, RefSyntaxError, Segment

Schema = dict[str, Any]

_STRING_SCHEMA: Schema = {"type": "string"}

#: The comparison capability. Its declared `left`/`right` accept every JSON type,
#: because which type is right depends on the OPERATOR — so the generic param
#: check can never catch `greater_than` against a string. `_operand_target`
#: narrows the target per operator, which is all it takes for `is_assignable`
#: to do the work it already does everywhere else.
CONDITION_REF = "logic.condition.evaluate"


def _operand_target(operator: Any, declared: Schema) -> Schema:
    """The schema an operand must satisfy for this operator.

    Falls back to the capability's declared union for operators that genuinely
    take any type (equality, presence), so this only ever narrows.
    """
    spec = OPERATORS.get(operator) if isinstance(operator, str) else None
    if spec is None:
        return declared
    _, types = spec
    if not types:
        return declared
    return {"type": sorted(types)} if len(types) > 1 else {"type": next(iter(types))}


def _check_condition_operator(
    op: OpSpec, operator: Any, errors: list[MappingError]
) -> None:
    """`operator` is an authoring decision, never a setup question.

    A missing required field is normally SOFT — it becomes a question the user
    answers at install. That is wrong here: nobody installing a template picks
    a comparison operator, and a condition step without one publishes clean and
    then fails the run permanently, because the engine throws
    ConditionTypeException on an unknown operator and that is a non-retryable
    workflow failure. So this is hard, and it is checked here rather than left
    to `required_missing`.

    It also closes the `{"and": [...]}` trap: a condition authored as a boolean
    tree has no `operator` at all, so it is refused at publish instead of
    reaching the engine, which has never been taught to walk one.
    """
    if operator is None:
        errors.append(
            MappingError(
                op.op_id,
                "params.operator",
                "condition_operator_missing",
                "a condition needs an `operator`; a boolean tree "
                "({and: [...]}) is not executable — use one comparison per step",
            )
        )
        return
    if not isinstance(operator, str) or operator not in OPERATORS:
        errors.append(
            MappingError(
                op.op_id,
                "params.operator",
                "condition_operator_unknown",
                f"unknown operator {operator!r}; expected one of {sorted(OPERATORS)}",
            )
        )
        return
    if operator in UNARY and op.params.get("right") is not None:
        errors.append(
            MappingError(
                op.op_id,
                "params.right",
                "condition_operand_unused",
                f"{operator!r} takes only `left`; drop `right`",
            )
        )


@dataclass(frozen=True)
class MappingError:
    op_id: str
    where: str  # param path ("params.message.vars.body") or "when"
    code: str
    message: str


@dataclass(frozen=True, slots=True)
class MappingValidationResult:
    """The lowered guards and all remaining shared-validator errors."""

    errors: list[MappingError]
    guards: dict[str, dict[str, Any] | None]

    @property
    def valid(self) -> bool:
        return not self.errors


class OpSpec(BaseModel):
    """The validator's view of one lowered op — map from run_plan/workflow steps."""

    model_config = ConfigDict(extra="ignore")

    op_id: str = Field(min_length=1)
    capability_ref: str = Field(min_length=1)
    params: dict[str, Any] = Field(default_factory=dict)
    when: Any = None
    #: A trigger rather than a step. Referenceable like a step (the engine seeds
    #: the fired event under `steps.<trigger_id>.output`), unless ambiguous.
    is_trigger: bool = False


class CapabilitySchemas(BaseModel):
    """Catalog subset the validator needs per capability_ref."""

    model_config = ConfigDict(extra="ignore")

    input_schema: dict[str, Any] = Field(default_factory=dict)
    output_schema: dict[str, Any] = Field(default_factory=dict)
    category: str = ""
    side_effecting: bool = False
    safety: dict[str, Any] | None = None


class _PathIntoArtifactError(Exception):
    pass


def validate_ops(
    ops: list[OpSpec],
    *,
    inputs_schema: Schema | None = None,
    catalog: Mapping[str, CapabilitySchemas],
) -> list[MappingError]:
    """Validate every edge; returns [] only for a fully sound plan."""
    errors: list[MappingError] = []
    inputs_schema = inputs_schema or {"type": "object", "properties": {}}
    by_step: dict[str, tuple[int, OpSpec]] = {}
    parsed_when: dict[str, When | None] = {}

    for index, op in enumerate(ops):
        if op.op_id in by_step:
            errors.append(
                MappingError(op.op_id, "op_id", "duplicate_op", f"duplicate op_id {op.op_id!r}")
            )
        by_step[op.op_id] = (index, op)

    for index, op in enumerate(ops):
        entry = catalog.get(op.capability_ref)
        if entry is None:
            errors.append(
                MappingError(
                    op.op_id,
                    "capability_ref",
                    "unknown_capability",
                    f"{op.capability_ref!r} is not in the catalog",
                )
            )
            parsed_when[op.op_id] = None
            continue

        when = _parse_op_when(op, errors)
        parsed_when[op.op_id] = when
        checker = _EdgeChecker(
            op=op,
            index=index,
            entry=entry,
            when=when,
            ops=ops,
            by_step=by_step,
            parsed_when=parsed_when,
            catalog=catalog,
            inputs_schema=inputs_schema,
            errors=errors,
        )
        checker.check_when_refs()
        checker.check_required_covered()
        input_root = entry.input_schema or {}
        properties = deref(input_root, input_root).get("properties", {})
        is_condition = op.capability_ref == CONDITION_REF
        operator = op.params.get("operator") if is_condition else None
        if is_condition:
            _check_condition_operator(op, operator, errors)
        for name, value in op.params.items():
            target = properties.get(name) if isinstance(properties, dict) else None
            if target is None:
                errors.append(
                    MappingError(
                        op.op_id,
                        f"params.{name}",
                        "unknown_param",
                        f"{op.capability_ref} declares no input field {name!r}",
                    )
                )
                continue
            if is_condition and name in ("left", "right"):
                target = _operand_target(operator, target)
            checker.check_value(value, target, input_root, f"params.{name}")
        checker.check_approval_dominance()

    return errors


def validate_published_outputs(
    outputs: Mapping[str, Any],
    ops: list[OpSpec],
    *,
    inputs_schema: Schema | None = None,
    catalog: Mapping[str, CapabilitySchemas],
) -> list[MappingError]:
    """Validate workflow-level map.v1 outputs after every executable op.

    A synthetic final sink lets the normal edge checker enforce step existence,
    output-schema paths, and conditional availability without maintaining a
    second reference validator.
    """
    syntax_errors: list[MappingError] = []
    for name, value in outputs.items():
        try:
            validate_output_values({name: value})
        except (MappingSyntaxError, RefSyntaxError) as exc:
            syntax_errors.append(
                MappingError(
                    op_id="workflow",
                    where=f"outputs.{name}",
                    code="mapping_syntax",
                    message=str(exc),
                )
            )
    if syntax_errors or not outputs:
        return syntax_errors

    sink_ref = "__workflow.outputs.publish@v1"
    sink_id = "__workflow_outputs__"
    sink_catalog = dict(catalog)
    sink_catalog[sink_ref] = CapabilitySchemas(
        input_schema={
            "type": "object",
            "properties": {name: {} for name in outputs},
            "required": list(outputs),
            "additionalProperties": False,
        }
    )
    sink = OpSpec(
        op_id=sink_id,
        capability_ref=sink_ref,
        params=dict(outputs),
    )
    errors = validate_ops(
        [*ops, sink],
        inputs_schema=inputs_schema,
        catalog=sink_catalog,
    )
    return [
        MappingError(
            op_id="workflow",
            where=(
                "outputs." + error.where.removeprefix("params.")
                if error.where.startswith("params.")
                else error.where
            ),
            code=error.code,
            message=error.message,
        )
        for error in errors
        if error.op_id == sink_id
    ]


def _parse_op_when(op: OpSpec, errors: list[MappingError]) -> When | None:
    if op.when is None:
        return None
    try:
        return parse_when(op.when)
    except (WhenSyntaxError, RefSyntaxError) as exc:
        errors.append(MappingError(op.op_id, "when", "when_syntax", str(exc)))
        return None


class _EdgeChecker:
    """All edge checks for one op (kept together so context threads once)."""

    def __init__(
        self,
        *,
        op: OpSpec,
        index: int,
        entry: CapabilitySchemas,
        when: When | None,
        ops: list[OpSpec],
        by_step: dict[str, tuple[int, OpSpec]],
        parsed_when: dict[str, When | None],
        catalog: Mapping[str, CapabilitySchemas],
        inputs_schema: Schema,
        errors: list[MappingError],
    ) -> None:
        self.op = op
        self.index = index
        self.entry = entry
        self.when = when
        self.ops = ops
        self.by_step = by_step
        self.parsed_when = parsed_when
        self.catalog = catalog
        self.inputs_schema = inputs_schema
        self.errors = errors

    def fail(self, where: str, code: str, message: str) -> None:
        self.errors.append(MappingError(self.op.op_id, where, code, message))

    def _trigger_count(self) -> int:
        return sum(1 for op in self.ops if op.is_trigger)

    # -- refs ---------------------------------------------------------------

    def source_schema(self, ref: Ref, where: str, *, in_coalesce: bool) -> Schema | None:
        """Schema at the ref's path, plus ordering/availability checks."""
        path = ref.path
        if path.root == "inputs":
            root = self.inputs_schema
            base = deref(root, root).get("properties", {})
            schema = _walk_schema(
                {"type": "object", "properties": base} if isinstance(base, dict) else {},
                path.segments,
                root,
            )
            if schema is None:
                self.fail(where, "unknown_input", f"no workflow input at {ref.raw!r}")
            return schema

        producer = self.by_step.get(path.step_id or "")
        if producer is None:
            self.fail(where, "unknown_step", f"{ref.raw!r} references a step that does not exist")
            return None
        producer_index, producer_op = producer
        if producer_op.is_trigger and self.op.is_trigger:
            self.fail(
                where,
                "trigger_self_ref",
                f"{ref.raw!r} — a trigger cannot read trigger data; it IS the source",
            )
            return None
        if producer_op.is_trigger and self._trigger_count() > 1 and not in_coalesce:
            self.fail(
                where,
                "trigger_ref_ambiguous",
                f"{ref.raw!r} reads one trigger of several, but only the FIRED trigger "
                "carries data on a given run — wrap the trigger refs in $coalesce so "
                "whichever source fired supplies the value",
            )
            return None
        if producer_index >= self.index:
            self.fail(
                where,
                "forward_ref",
                f"{ref.raw!r} references step {path.step_id!r} which runs at or after this op",
            )
            return None
        producer_entry = self.catalog.get(producer_op.capability_ref)
        if producer_entry is None:
            return None  # already reported as unknown_capability on the producer
        if not in_coalesce:
            producer_when = self.parsed_when.get(producer_op.op_id)
            if producer_when is not None and not implies(self.when, producer_when):
                self.fail(
                    where,
                    "conditional_availability",
                    f"{ref.raw!r} is only produced when {path.step_id!r} runs; guard this op "
                    "with the same condition or merge branches via $coalesce",
                )
        root = producer_entry.output_schema or {}
        try:
            schema = _walk_schema(root, path.segments, root)
        except _PathIntoArtifactError:
            self.fail(
                where,
                "path_into_artifact",
                f"{ref.raw!r} paths INTO an artifact — pass the artifact whole or add a "
                "transform step",
            )
            return None
        if schema is None:
            self.fail(
                where,
                "unknown_output_path",
                f"{ref.raw!r} does not exist in {producer_op.capability_ref}'s output schema",
            )
        return schema

    # -- values ---------------------------------------------------------------

    def check_value(self, value: Any, target: Schema, target_root: Schema, where: str) -> None:
        try:
            node = classify(value)
        except (MappingSyntaxError, RefSyntaxError) as exc:
            self.fail(where, "mapping_syntax", str(exc))
            return
        if isinstance(node, Ref):
            source = self.source_schema(node, where, in_coalesce=False)
            self._check_assignable(source, target, target_root, where, node.raw)
        elif isinstance(node, Template):
            if not is_assignable(_STRING_SCHEMA, target, target_root=target_root):
                self.fail(
                    where,
                    "type_mismatch",
                    "$template produces a string but the target field is not string-typed",
                )
            for name, ref in node.vars.items():
                source = self.source_schema(ref, f"{where}.vars.{name}", in_coalesce=False)
                self._check_interpolatable(source, f"{where}.vars.{name}", ref.raw)
        elif isinstance(node, Coalesce):
            for position, ref in enumerate(node.refs):
                source = self.source_schema(ref, f"{where}.$coalesce[{position}]", in_coalesce=True)
                self._check_assignable(
                    source, target, target_root, f"{where}.$coalesce[{position}]", ref.raw
                )
        elif isinstance(value, dict):
            target = deref(target, target_root)
            properties = target.get("properties", {})
            for key, item in value.items():
                sub = properties.get(key) if isinstance(properties, dict) else None
                if sub is None:
                    additional = target.get("additionalProperties")
                    sub = additional if isinstance(additional, dict) else None
                if sub is None and target.get("additionalProperties") is False:
                    self.fail(
                        f"{where}.{key}",
                        "unknown_param",
                        f"target object does not allow property {key!r}",
                    )
                    continue
                if sub is not None:
                    self.check_value(item, sub, target_root, f"{where}.{key}")
                elif _contains_mapping_objects(item):
                    self.check_value(item, {}, target_root, f"{where}.{key}")
        elif isinstance(value, list):
            target = deref(target, target_root)
            items = target.get("items")
            sub = items if isinstance(items, dict) else {}
            for position, item in enumerate(value):
                self.check_value(item, sub, target_root, f"{where}[{position}]")
        else:
            self._check_literal(value, target, target_root, where)

    def _check_assignable(
        self,
        source: Schema | None,
        target: Schema,
        target_root: Schema,
        where: str,
        raw: str,
    ) -> None:
        if source is None:
            return  # path error already recorded
        if not is_assignable(source, target, target_root=target_root):
            self.fail(
                where,
                "type_mismatch",
                f"{raw!r} is not assignable to this field (source schema does not "
                "provably satisfy the target — reshape with a transform step)",
            )

    def _check_interpolatable(self, source: Schema | None, where: str, raw: str) -> None:
        """A template var must render as text, and the runtime renders scalars and
        lists of scalars. Checked here so a list of objects fails at authoring time
        rather than mid-run — the resolver enforces the same rule."""
        if source is None:
            return  # path error already recorded
        kind = deref(source, source).get("type")
        if kind in ("string", "number", "integer", "boolean", None):
            return
        if kind == "array":
            items = deref(source.get("items") or {}, source)
            if items.get("type") in ("string", "number", "integer", "boolean", None):
                return
            self.fail(
                where,
                "type_mismatch",
                f"{raw!r} is a list of objects; interpolating it has no defined text "
                f"form — project the field you want, e.g. {raw}[].<field>",
            )
            return
        self.fail(
            where,
            "type_mismatch",
            f"{raw!r} is an object; interpolating it has no defined text form — "
            "reference a scalar field of it instead",
        )

    def _check_literal(self, value: Any, target: Schema, target_root: Schema, where: str) -> None:
        schema = {**deref(target, target_root)}
        defs = target_root.get("$defs")
        if isinstance(defs, dict) and "$defs" not in schema:
            schema["$defs"] = defs
        validator = Draft202012Validator(schema)
        for issue in validator.iter_errors(value):
            self.fail(where, "literal_invalid", issue.message)

    # -- op-level -------------------------------------------------------------

    def check_when_refs(self) -> None:
        if self.when is None:
            return
        for leaf in when_leaves(self.when):
            self.source_schema(leaf.ref, "when", in_coalesce=False)

    def check_required_covered(self) -> None:
        root = self.entry.input_schema or {}
        required = deref(root, root).get("required", [])
        if not isinstance(required, list):
            return
        for name in required:
            if name not in self.op.params:
                self.fail(
                    f"params.{name}",
                    "required_missing",
                    f"required input field {name!r} has no mapping",
                )

    def check_approval_dominance(self) -> None:
        safety = self.entry.safety or {}
        if not safety.get("requires_approval"):
            return
        guard_leaves = when_leaves(self.when) if self.when is not None else []
        for leaf in guard_leaves:
            if not _is_approved_leaf(leaf):
                continue
            producer = self.by_step.get(leaf.ref.path.step_id or "")
            if producer is None:
                continue
            _, producer_op = producer
            producer_entry = self.catalog.get(producer_op.capability_ref)
            if producer_entry is None or producer_entry.category != "human":
                continue
            producer_when = self.parsed_when.get(producer_op.op_id)
            if implies(self.when, producer_when):
                return  # approval dominates AND gates this op
        self.fail(
            "when",
            "approval_required",
            f"{self.op.capability_ref} requires approval: guard this op on a dominating "
            "human approval's output.approved == true",
        )


def _is_approved_leaf(leaf: WhenLeaf) -> bool:
    path = leaf.ref.path
    return (
        path.root == "steps"
        and leaf.equals is True
        and len(path.segments) == 1
        and path.segments[0] == "approved"
    )


def _walk_schema(schema: Schema, segments: tuple[Segment, ...], root: Schema) -> Schema | None:
    """Walk output/input schema by path segments; None = path not declared."""
    current = deref(schema, root)
    for position, segment in enumerate(segments):
        if is_artifact_schema(current):
            raise _PathIntoArtifactError
        if segment is PROJECT:
            # `[]` maps the rest over the list, so the declared type is an array of
            # whatever the remainder resolves to.
            items = current.get("items")
            if current.get("type") not in (None, "array") or not isinstance(items, dict):
                return None
            projected = _walk_schema(deref(items, root), segments[position + 1 :], root)
            return (
                None
                if projected is None
                else _carrying_defs({"type": "array", "items": projected}, root)
            )
        if isinstance(segment, int):
            declared = current.get("type")
            items = current.get("items")
            if declared not in (None, "array") or not isinstance(items, dict):
                return None
            current = deref(items, root)
        else:
            properties = current.get("properties")
            if isinstance(properties, dict) and segment in properties:
                current = deref(properties[segment], root)
                continue
            additional = current.get("additionalProperties")
            if isinstance(additional, dict):
                current = deref(additional, root)
                continue
            return None
    return _carrying_defs(current, root)


def _carrying_defs(schema: Schema, root: Schema) -> Schema:
    """Return the schema with the root's `$defs` attached, so a caller holding only
    this fragment can still resolve its internal `$ref`s."""
    defs = root.get("$defs")
    if not isinstance(defs, dict) or "$defs" in schema:
        return schema
    return {**schema, "$defs": defs}


def _contains_mapping_objects(value: Any) -> bool:
    """Whether anything inside this value is a reference the validator must resolve.

    A STRING counts. It did not, and that was a hole you could delete a step
    through: this decides whether to descend into a value whose target schema
    says nothing about it (a free-form object), and a bare
    ``"{{$.steps.x.output.y}}"`` sitting in such an object was classified as
    inert. Nothing resolved it, so nothing knew the step was still needed, and
    removing that step was `applied` — leaving a reference pointing at a step
    that no longer exists.

    `{{` is the parser's own trigger for treating a string as a ref or template
    (see `mapping.model._parse_tokens`), so the two agree by construction rather
    than by a second rule kept in step by hand.
    """
    if isinstance(value, str):
        return "{{" in value
    if isinstance(value, dict):
        if set(value.keys()) & {"$ref", "$template", "$coalesce"}:
            return True
        return any(_contains_mapping_objects(item) for item in value.values())
    if isinstance(value, list):
        return any(_contains_mapping_objects(item) for item in value)
    return False
