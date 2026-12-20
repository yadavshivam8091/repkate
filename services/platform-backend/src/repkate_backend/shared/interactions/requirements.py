"""Turning "this isn't ready" into "here's what I need from you".

Three things can stop a workflow going live — an unconnected account, a blank
the template declared, a step parameter nobody filled — and each is found by a
different checker at a different moment. The TRANSLATION into a question is the
same deterministic act every time: a name, plus whoever defined the thing said
what it is. No model is involved, which is exactly why it belongs in one place.

Pure functions over plain data on purpose: the framework layer imports no
service module, so the callers keep their own lookups (catalog, readiness) and
share only the wording.

The authoring agent deliberately does NOT use this. Its questions come from a
model reasoning about intent, not from a validator pointing at a field.
"""

from __future__ import annotations

from typing import Any, cast

from .items import ClarificationItem, ValueType

#: Connections first: nothing else can even be tested until an account is
#: linked, and asking for six values before saying "Gmail isn't connected"
#: wastes the answer.
ORDER = {"connection": 0, "input": 1, "param": 2}


def from_connection(*, key: str, label: str = "") -> ClarificationItem:
    """An account the workflow needs linked.

    The one converter that did not exist: readiness has always known this, in
    its own shape, and nothing turned it into something a user could answer —
    so the connection branch of the clarification card was never reachable.

    The provider travels in the KEY (`connector_ref:gmail`), because that is
    already the contract: the connection card resolves a connector by taking
    the last `:`-separated segment. Keep readiness' key verbatim.
    """
    name = label.strip() or key.split(":")[-1].replace("_", " ").title()
    return ClarificationItem(
        key=key,
        question=f"Connect {name} to continue.",
        clarification_type="connection",
        section="connections",
    )


#: JSON Schema types we can put a value into. Anything else (or a union) is
#: treated as a string, which is what the client did for everything before.
VALUE_TYPES = {"string", "number", "integer", "boolean", "array", "object"}


def _value_type(declared: Any) -> ValueType:
    """The schema's own `type`, when it is one we can answer.

    A list (`["string", "null"]`) or a missing type falls back to string: the
    caller has to render SOMETHING, and a text box is the honest default.
    """
    if isinstance(declared, str) and declared in VALUE_TYPES:
        return cast(ValueType, declared)
    return "string"


def from_declared_input(name: str, spec: dict[str, Any]) -> ClarificationItem:
    """A blank the workflow declared and nobody filled.

    The question is the input's own `description`; a template author writing a
    good one is what makes setup readable.
    """
    label = str(spec.get("label") or name.replace("_", " ")).strip()
    return ClarificationItem(
        key=f"inputs.{name}",
        question=str(spec.get("description") or f"Provide {label.lower()}."),
        input_type="text_input",
        # A declared input calls its type `kind`; `type` too, for inputs that
        # came from a JSON Schema rather than from the authoring operations.
        value_type=_value_type(spec.get("type") or spec.get("kind")),
        section="setup",
    )


def from_missing_param(
    *, op_id: str, field: str, schema_property: dict[str, Any]
) -> ClarificationItem:
    """A required step parameter with no mapping.

    The question comes from the CAPABILITY's own schema — whoever defined it
    wrote the words. The validator's prose ("required input field 'x' has no
    mapping") must never reach a user-facing string.
    """
    label = field.replace("_", " ").replace(".", " ").strip().capitalize()
    question = str(
        schema_property.get("description")
        or schema_property.get("title")
        or f"Provide {label.lower()}."
    )
    enum = schema_property.get("enum")
    options = [str(option) for option in enum] if isinstance(enum, list) else []
    default = schema_property.get("default")
    return ClarificationItem(
        key=f"{op_id}.{field}",
        question=question,
        input_type="dropdown" if options else "text_input",
        # The bug this fixes: the schema was right here, with `type: "array"` in
        # it, and only its description and enum were ever read. The step's own
        # definition knows what shape the answer must be; nothing downstream can
        # work it out afterwards.
        value_type=_value_type(schema_property.get("type")),
        options=options,
        default=str(default) if isinstance(default, (str, int, float)) else None,
        section=op_id,
    )


def in_answer_order(items: list[ClarificationItem]) -> list[ClarificationItem]:
    """Connections, then blanks, then step parameters."""
    return sorted(
        items,
        key=lambda item: ORDER.get(
            "connection"
            if item.clarification_type == "connection"
            else "input"
            if item.key.startswith("inputs.")
            else "param",
            9,
        ),
    )
