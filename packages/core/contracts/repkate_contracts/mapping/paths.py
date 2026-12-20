"""Ref path grammar (D2): dot segments, [n] indexing, [] projection, bracket-quoted
odd names.

Roots ``inputs`` and ``steps`` are active; ``item``/``loop``/``env``/``run`` are
reserved for map.v2 (rejected now so future growth is additive, not breaking).
``steps`` refs are always ``steps.<step_id>.output[...]`` — the only surface a
step exposes is its declared output.

``[]`` projects the rest of the path across a list: ``messages[].subject`` is the
subject of every message. Without it, pulling one field out of a list needs a
transform step, which is a lot of machinery for "the subjects of these emails".
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

MAX_REF_DEPTH = 16

ACTIVE_ROOTS = frozenset({"inputs", "steps"})
RESERVED_ROOTS = frozenset({"item", "loop", "env", "run"})


class Projection:
    """The ``[]`` segment. A singleton so segments stay comparable by identity."""

    __slots__ = ()

    def __repr__(self) -> str:
        return "[]"


#: The one `[]` instance; compare with `is PROJECT`.
PROJECT: Final = Projection()

#: One path segment: a property name, a list index, or a projection.
Segment = str | int | Projection


class RefSyntaxError(ValueError):
    """The ref string does not parse under the map.v1 path grammar."""


class ReservedRootError(RefSyntaxError):
    """The ref uses a root reserved for a future grammar version."""


@dataclass(frozen=True)
class RefPath:
    """A parsed ``$ref`` path.

    ``segments`` are the path AFTER the fixed prefix: after ``inputs.`` for
    input refs, after ``steps.<id>.output`` for step refs (empty = whole output).
    """

    raw: str
    root: str  # "inputs" | "steps"
    step_id: str | None
    segments: tuple[Segment, ...]

    @property
    def projects(self) -> bool:
        """True when the path contains ``[]``, so it resolves to a list."""
        return any(segment is PROJECT for segment in self.segments)


def parse(raw: str) -> RefPath:
    """Parse a ref string; raise RefSyntaxError / ReservedRootError loudly."""
    tokens = _tokenize(raw)
    if not tokens or not isinstance(tokens[0], str):
        raise RefSyntaxError(f"ref {raw!r}: must start with a root name")
    if len(tokens) > MAX_REF_DEPTH:
        raise RefSyntaxError(f"ref {raw!r}: exceeds max depth {MAX_REF_DEPTH}")
    root = tokens[0]
    if root in RESERVED_ROOTS:
        raise ReservedRootError(f"ref {raw!r}: root {root!r} is reserved for a future map version")
    if root not in ACTIVE_ROOTS:
        raise RefSyntaxError(f"ref {raw!r}: unknown root {root!r} (use inputs or steps)")
    if root == "inputs":
        rest = tuple(tokens[1:])
        if not rest:
            raise RefSyntaxError(f"ref {raw!r}: inputs ref must name an input")
        if not isinstance(rest[0], str):
            raise RefSyntaxError(f"ref {raw!r}: input name cannot be an index")
        return RefPath(raw=raw, root="inputs", step_id=None, segments=rest)
    if len(tokens) < 3 or not isinstance(tokens[1], str) or tokens[2] != "output":
        raise RefSyntaxError(f"ref {raw!r}: steps refs have the shape steps.<step_id>.output[...]")
    return RefPath(raw=raw, root="steps", step_id=tokens[1], segments=tuple(tokens[3:]))


def _tokenize(raw: str) -> list[Segment]:
    """Scan a path into name/index tokens. No regex, no expression grammar."""
    tokens: list[Segment] = []
    i, n = 0, len(raw)
    expect_name = True  # a '.' or start-of-string must be followed by a name
    while i < n:
        ch = raw[i]
        if ch == ".":
            if expect_name:
                raise RefSyntaxError(f"ref {raw!r}: empty segment at position {i}")
            expect_name = True
            i += 1
        elif ch == "[":
            if expect_name:
                raise RefSyntaxError(f"ref {raw!r}: '[' cannot follow '.'")
            i += 1
            if i < n and raw[i] in "\"'":
                quote = raw[i]
                end = raw.find(quote, i + 1)
                if end < 0:
                    raise RefSyntaxError(f"ref {raw!r}: unterminated quoted segment")
                tokens.append(raw[i + 1 : end])
                i = end + 1
                if i >= n or raw[i] != "]":
                    raise RefSyntaxError(f"ref {raw!r}: expected ']' after quoted segment")
                i += 1
            elif i < n and raw[i] == "]":
                tokens.append(PROJECT)
                i += 1
            else:
                end = raw.find("]", i)
                if end < 0:
                    raise RefSyntaxError(f"ref {raw!r}: unterminated index")
                digits = raw[i:end]
                if not digits.isdigit():
                    raise RefSyntaxError(
                        f"ref {raw!r}: index must be digits or empty for [], got {digits!r}"
                    )
                tokens.append(int(digits))
                i = end + 1
        else:
            start = i
            while i < n and (raw[i].isalnum() or raw[i] == "_"):
                i += 1
            if i == start:
                raise RefSyntaxError(f"ref {raw!r}: unexpected character {ch!r} at position {i}")
            if not expect_name and tokens:
                raise RefSyntaxError(f"ref {raw!r}: missing '.' before segment at position {start}")
            tokens.append(raw[start:i])
            expect_name = False
    if expect_name and tokens:
        raise RefSyntaxError(f"ref {raw!r}: trailing '.'")
    return tokens
