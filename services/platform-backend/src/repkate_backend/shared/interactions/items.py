"""ClarificationItem — the one shape for anything the user is asked to provide. Lives in `shared/` because both sides of the operations contract speak it:"""


from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

#: The JSON types an answer can be. Named so callers can carry it through
#: without restating the literal.
ValueType = Literal["string", "number", "integer", "boolean", "array", "object"]


class ClarificationItem(BaseModel):
    """One piece of information the user needs to provide."""

    key: str                              # "channel", "message", "threshold"
    question: str                         # "Which Slack channel?"

    # What is being asked for: a value, a yes/no, or a linked account.
    clarification_type: Literal["general", "approval", "connection"] = "general"
    # How a "general" value is entered; ignored by the others.
    #   "text_input"   → free text
    #   "dropdown"     → one of `options`, nothing else
    #   "combobox"     → one of `options` OR the user's own value
    #   "multi_select" → any number of `options`; the answer is a list
    input_type: Literal["text_input", "dropdown", "combobox", "multi_select"] = "text_input"

    # Choices for dropdown/combobox. Empty for other types.
    options: list[str] = Field(default_factory=list)

    # The JSON type the ANSWER has to be, taken from the schema of whatever is
    # being filled in.
    #
    # Without this the client had no way to know that a field wanted a list, so
    # it sent the string the user typed and the whole plan was rejected with
    # "'42' is not of type 'array'" — a question no possible answer satisfied.
    # `input_type` is about the WIDGET; this is about the value, and one does
    # not imply the other: a comma-separated text box answers an array.
    value_type: ValueType = "string"

    # A value to prefill, which the user can accept or edit. Answering becomes one
    # tap instead of composing from scratch — and it shows what we'd have assumed.
    default: str | None = None

    # Whether the user MUST answer this before the intent can proceed.
    required: bool = True

    # "destructive" when saying yes undoes or stops something that already exists
    # (replacing a running version). Renders as a warning, not an ordinary question.
    severity: Literal["normal", "destructive"] = "normal"

    # When this value is needed:
    #   "authoring"    → must be answered before the workflow can be built (default)
    #   "provisioning" → can be deferred; workflow builds without it, blocked at publish
    #   "runtime"      → can be provided at run time; doesn't block publish
    resolve_at: Literal["authoring", "provisioning", "runtime"] = "authoring"

    # Which part of the plan this field belongs to — the step's display name when
    # a form spans several skills, so the frontend can group fields per step
    # (Zapier-style sections). None renders exactly as before; additive.
    section: str | None = None
