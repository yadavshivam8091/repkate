"""Actions — the closed verb set a button, row or form can fire (§4.4). Bound
json-render style (`{action, params}`), resolved A2UI style from the row
(`$item`), state (`$state`), selection (`$selection`) and an `ask` dialog.
The browser never sees a connector, workflow id or URL."""

from __future__ import annotations

import re
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .expressions import ItemRef, Scalar, SelectionRef, Value, Visible

_FIELD_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_ ]*$")


def _cfg(example: dict) -> ConfigDict:
    return ConfigDict(extra="forbid", json_schema_extra={"example": example})


class Confirm(BaseModel):
    """A confirm dialog; `${field}` in the title reads the row."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1)
    body: str | None = None


class AskField(BaseModel):
    """One value the dialog collects; merged into the action's params by name."""

    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    label: str = Field(min_length=1)
    kind: Literal["text", "number", "date", "choice", "person"] = "text"
    options: list[str] = Field(default_factory=list)
    required: bool = True


class _Binding(BaseModel):
    confirm: Confirm | None = None
    ask: list[AskField] = Field(default_factory=list)
    visible: Visible | None = None


class _Params(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RunPartParams(_Params):
    part: str = Field(min_length=1)
    #: `{"$selection": true}` makes the button bulk: one run per picked row.
    records: SelectionRef | None = None
    #: Input name → value; `ask` fields fill in by name.
    inputs: dict[str, Value | SelectionRef] = Field(default_factory=dict)


class RunPart(_Binding):
    """Run a named part now, with inputs from the row, state or a dialog."""

    model_config = _cfg(
        {"action": "run_part",
         "params": {"part": "Follow-up reminder", "inputs": {"phone": {"$item": "contact"}}},
         "ask": [{"name": "message", "label": "What should the reminder say?", "kind": "text"}],
         "confirm": {"title": "Send a reminder to ${name}?"}}
    )
    action: Literal["run_part"]
    params: RunPartParams


class EditParams(_Params):
    field: str = Field(min_length=1)
    #: `{"$selection": true}` makes the button bulk: every picked row is written.
    records: SelectionRef | None = None
    #: None = asked in the dialog under the field's name.
    value: Value | None = None


class Edit(_Binding):
    """Change one `set_by: person` field of the row in the store."""

    model_config = _cfg(
        {"action": "edit", "params": {"field": "owner"},
         "ask": [{"name": "owner", "label": "Assign to", "kind": "person"}]}
    )
    action: Literal["edit"]
    params: EditParams


class MoveStageParams(_Params):
    #: `{"$selection": true}` makes the button bulk: every picked row is moved.
    records: SelectionRef | None = None
    #: None = the lane dropped into, or asked.
    stage: Value | None = None


class MoveStage(_Binding):
    """Move the row to a stage, when stages are set by people."""

    model_config = _cfg({"action": "move_stage", "params": {"stage": "Won"}})
    action: Literal["move_stage"]
    params: MoveStageParams = Field(default_factory=MoveStageParams)


class AddParams(_Params):
    #: Preset values; the Form's fields supply the rest.
    values: dict[str, Value] = Field(default_factory=dict)


class Add(_Binding):
    """Add a row to the store — a Form's submit."""

    model_config = _cfg({"action": "add", "params": {"values": {"stage": "New"}}})
    action: Literal["add"]
    params: AddParams = Field(default_factory=AddParams)


class AnswerParams(_Params):
    interaction: Value = Field(default_factory=lambda: ItemRef.model_validate({"$item": "interaction"}))


class Answer(_Binding):
    """Answer the pending question on this row (approve, deny, reply)."""

    model_config = _cfg({"action": "answer", "params": {"interaction": {"$item": "interaction"}}})
    action: Literal["answer"]
    params: AnswerParams = Field(default_factory=AnswerParams)


class OpenParams(_Params):
    record: ItemRef | None = None
    section: str | None = None
    #: The NAME of a `link`-kind field, never a URL.
    url: str | None = None

    @field_validator("url")
    @classmethod
    def _url_is_a_field(cls, value: str | None) -> str | None:
        if value is not None and not _FIELD_NAME.match(value):
            raise ValueError("open.url must name a link field, never a literal URL")
        return value

    @model_validator(mode="after")
    def _exactly_one(self) -> OpenParams:
        if sum(v is not None for v in (self.record, self.section, self.url)) != 1:
            raise ValueError("open takes exactly one of record | section | url")
        return self


class Open(_Binding):
    """Open a record's detail, another section, or the link a field holds."""

    model_config = _cfg({"action": "open", "params": {"record": {"$item": "key"}}})
    action: Literal["open"]
    params: OpenParams


class AskParams(_Params):
    #: `${field}` templates the row.
    prompt: str = Field(min_length=1)


class Ask(_Binding):
    """Start a chat turn about this row in the app's conversation."""

    model_config = _cfg({"action": "ask", "params": {"prompt": "What do we know about ${name}?"}})
    action: Literal["ask"]
    params: AskParams


class ViewParams(_Params):
    state: str = Field(pattern=r"^/[A-Za-z0-9_][A-Za-z0-9_/-]*$")
    value: Scalar | ItemRef | None = None


class View(_Binding):
    """Set a client-state path — tabs, filters, sort."""

    model_config = _cfg({"action": "view", "params": {"state": "/tab", "value": "resolved"}})
    action: Literal["view"]
    params: ViewParams


class ExportParams(_Params):
    #: None = this section.
    section: str | None = None


class Export(_Binding):
    """Download the section's rows as CSV."""

    model_config = _cfg({"action": "export", "params": {}})
    action: Literal["export"]
    params: ExportParams = Field(default_factory=ExportParams)


Binding = Annotated[
    RunPart | Edit | MoveStage | Add | Answer | Open | Ask | View | Export,
    Field(discriminator="action"),
]

ACTIONS: dict[str, type[_Binding]] = {
    "run_part": RunPart,
    "edit": Edit,
    "move_stage": MoveStage,
    "add": Add,
    "answer": Answer,
    "open": Open,
    "ask": Ask,
    "view": View,
    "export": Export,
}

#: Actions that write the store (§6 rule 4).
STORE_ACTIONS = frozenset({"edit", "move_stage", "add"})


class ActionItem(BaseModel):
    """A labelled row action on a Table, Board, Cards, Queue or Detail."""

    model_config = ConfigDict(extra="forbid")
    label: str = Field(min_length=1)
    press: Binding
    visible: Visible | None = None
