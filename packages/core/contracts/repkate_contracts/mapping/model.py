"""map.v1 mapping values (D2) and the `when` boolean tree (D4) — pure data.

A param value is exactly one of: literal, a string carrying ``{{$.path}}``
reference tokens, or ``{"$coalesce": [tokens]}``.
`when` is a tree of ``{ref, equals}`` leaves under all/any/not composites.

References are written inline in the value, never as a wrapper object:

    "is:unread"                                  literal
    "{{$.inputs.channel}}"                       whole-value ref (native type)
    "Subject: {{$.steps.read.output.subject}}"   interpolated

One token alone in a field preserves the referenced value's type; a token
beside other text interpolates. Same spelling either way — only position
differs, so there is one form to learn rather than two.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from . import paths
from .paths import RefPath

MAX_TEMPLATE_LENGTH = 4096
MAX_TEMPLATE_VARS = 32

#: `$coalesce` is the one remaining object form — "first of these that resolves"
#: has no obvious inline spelling, so it stays explicit. Its items are tokens.
RESERVED_KEYS = frozenset({"$coalesce"})


#: A reference token: ``{{$.<path>}}``. The path inside is the ordinary map.v1
#: path grammar (see `paths.py`); `$.` is only the marker that says "this is a
#: reference, not text".
REF_TOKEN_RE = re.compile(r"\{\{\s*\$\.([^{}]*?)\s*\}\}")

#: Placeholders in a PARSED template — the generated `{{__refN}}` names this
#: module writes, which the resolver substitutes. Never author-facing.
PLACEHOLDER_RE = re.compile(r"\{\{([A-Za-z_][A-Za-z0-9_]*)\}\}")

#: Any `{{…}}` at all, so a token that ISN'T a well-formed `{{$.path}}` is a
#: loud error rather than silently surviving as literal text.
_ANY_BRACES_RE = re.compile(r"\{\{.*?\}\}")

#: Interpolated refs are lowered onto `Template.vars` under generated names, so
#: the resolver and validator downstream keep working unchanged. Double-
#: underscore marks them as internal: these names only ever exist between this
#: parser and the resolver, and must not collide with anything an author writes.
_VAR_PREFIX = "__ref"

Scalar = str | int | float | bool | None


class MappingSyntaxError(ValueError):
    """A $-object does not match the map.v1 grammar."""


@dataclass(frozen=True)
class Ref:
    raw: str
    path: RefPath


@dataclass(frozen=True)
class Template:
    text: str
    vars: dict[str, Ref]

    def placeholders(self) -> list[str]:
        return PLACEHOLDER_RE.findall(self.text)


@dataclass(frozen=True)
class Coalesce:
    refs: tuple[Ref, ...]


def classify(value: Any) -> Ref | Template | Coalesce | None:
    """Classify one param value; None means plain literal (incl. containers).

    A string carrying `{{$.path}}` tokens is a reference or a template; a dict
    touching a reserved key but not matching its exact shape is a loud error,
    never silently treated as a literal.
    """
    if isinstance(value, str):
        return _parse_tokens(value)
    if not isinstance(value, dict):
        return None
    reserved = RESERVED_KEYS & value.keys()
    if not reserved:
        return None
    return _parse_coalesce_object(value)


def _parse_tokens(text: str) -> Ref | Template | None:
    """A string is a whole-value ref, an interpolated template, or a literal.

    Whole-value only when a single token IS the entire value: that is what lets
    a list stay a list and a number stay a number, where interpolation would
    stringify it.
    """
    if "{{" not in text:
        return None
    if len(text) > MAX_TEMPLATE_LENGTH:
        raise MappingSyntaxError(f"value exceeds {MAX_TEMPLATE_LENGTH} chars")

    matches = list(REF_TOKEN_RE.finditer(text))
    # Every `{{…}}` must be a well-formed reference. A leftover means something
    # like `{{name}}` (a bare placeholder with no path) — the most likely
    # authoring mistake, and one that would otherwise ship as literal text.
    if len(_ANY_BRACES_RE.findall(text)) != len(matches) or "{{" in _ANY_BRACES_RE.sub("", text):
        raise MappingSyntaxError(
            f"{text[:80]!r} contains '{{{{' that is not a {{{{$.path}}}} reference"
        )
    if not matches:
        return None
    if len(matches) > MAX_TEMPLATE_VARS:
        raise MappingSyntaxError(f"value exceeds {MAX_TEMPLATE_VARS} references")

    only = matches[0]
    if len(matches) == 1 and only.group(0) == text.strip():
        return _ref(only.group(1))

    variables: dict[str, Ref] = {}
    rendered: list[str] = []
    cursor = 0
    for index, match in enumerate(matches):
        name = f"{_VAR_PREFIX}{index}"
        variables[name] = _ref(match.group(1))
        rendered.append(text[cursor : match.start()])
        rendered.append(f"{{{{{name}}}}}")
        cursor = match.end()
    rendered.append(text[cursor:])
    return Template(text="".join(rendered), vars=variables)


def _ref(path: str) -> Ref:
    if not path:
        raise MappingSyntaxError("reference token is empty: '{{$.}}'")
    return Ref(raw=path, path=paths.parse(path))


def validate_output_values(values: Mapping[str, Any]) -> None:
    """Validate published workflow outputs as explicit map.v1 expressions.

    Published outputs are data exported from the run state, so a bare literal
    is not meaningful here — each must reference something.
    """
    for name, value in values.items():
        if not isinstance(name, str) or not name:
            raise MappingSyntaxError("published output names must be non-empty strings")
        node = classify(value)
        if not isinstance(node, Ref | Template | Coalesce):
            raise MappingSyntaxError(
                f"published output {name!r} must reference a value, "
                'e.g. "{{$.steps.read.output.messages}}"'
            )


def _parse_coalesce_object(value: dict[str, Any]) -> Coalesce:
    if set(value.keys()) != {"$coalesce"}:
        raise MappingSyntaxError(f"$coalesce object must have exactly one key, got {sorted(value)}")
    items = value["$coalesce"]
    if not isinstance(items, list) or len(items) < 2:
        raise MappingSyntaxError("$coalesce must be a list of at least two {{$.path}} references")
    refs: list[Ref] = []
    for item in items:
        parsed = classify(item)
        if not isinstance(parsed, Ref):
            raise MappingSyntaxError(
                "$coalesce items must each be a single whole-value reference, "
                'e.g. "{{$.steps.a.output.x}}"'
            )
        refs.append(parsed)
    return Coalesce(refs=tuple(refs))


# --- when tree (D4) ---------------------------------------------------------


class WhenSyntaxError(ValueError):
    """A when tree does not match the map.v1 condition grammar."""


@dataclass(frozen=True)
class WhenLeaf:
    ref: Ref
    equals: Scalar


@dataclass(frozen=True)
class WhenAll:
    children: tuple[When, ...]


@dataclass(frozen=True)
class WhenAny:
    children: tuple[When, ...]


@dataclass(frozen=True)
class WhenNot:
    child: When


When = WhenLeaf | WhenAll | WhenAny | WhenNot


def parse_when(data: Any) -> When:
    """Parse a when tree; loud on any shape outside the grammar."""
    if not isinstance(data, dict):
        raise WhenSyntaxError(f"when must be an object, got {type(data).__name__}")
    keys = set(data.keys())
    if keys == {"ref", "equals"}:
        raw = data["ref"]
        if not isinstance(raw, str):
            raise WhenSyntaxError("when leaf ref must be a string path")
        equals = data["equals"]
        if equals is not None and not isinstance(equals, str | int | float | bool):
            raise WhenSyntaxError("when leaf equals must be a JSON scalar")
        return WhenLeaf(ref=Ref(raw=raw, path=paths.parse(raw)), equals=equals)
    if keys == {"all"} or keys == {"any"}:
        key = next(iter(keys))
        children = data[key]
        if not isinstance(children, list) or not children:
            raise WhenSyntaxError(f"when {key!r} must be a non-empty list")
        parsed = tuple(parse_when(child) for child in children)
        return WhenAll(parsed) if key == "all" else WhenAny(parsed)
    if keys == {"not"}:
        return WhenNot(parse_when(data["not"]))
    raise WhenSyntaxError(
        f"when object must be {{ref,equals}} | {{all}} | {{any}} | {{not}}, got keys {sorted(keys)}"
    )


def when_leaves(when: When) -> list[WhenLeaf]:
    """Every leaf in the tree (for ref validation)."""
    if isinstance(when, WhenLeaf):
        return [when]
    if isinstance(when, WhenNot):
        return when_leaves(when.child)
    return [leaf for child in when.children for leaf in when_leaves(child)]


def _conjuncts(when: When) -> list[When]:
    """Flatten nested all() into its conjunct list; anything else is atomic."""
    if isinstance(when, WhenAll):
        return [c for child in when.children for c in _conjuncts(child)]
    return [when]


def implies(stronger: When | None, weaker: When | None) -> bool:
    """Conservative guard implication: does `stronger` guarantee `weaker`?

    True only when provable STRUCTURALLY: weaker is absent, trees are equal, or
    every conjunct of weaker appears verbatim among stronger's conjuncts.
    Unprovable = False (the validator then demands $coalesce or a shared guard).
    """
    if weaker is None:
        return True
    if stronger is None:
        return False
    if stronger == weaker:
        return True
    strong_parts = _conjuncts(stronger)
    return all(any(w == s for s in strong_parts) for w in _conjuncts(weaker))
