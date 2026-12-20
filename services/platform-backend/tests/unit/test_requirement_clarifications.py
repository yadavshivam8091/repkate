"""One wording for "what's still needed", whoever asks.

Three checkers find three kinds of blocker at three different moments — an
unlinked account, a declared blank, an unfilled step parameter. Turning any of
them into a question is deterministic, so it happens in one place; the publish
gate, the chat and an app's setup page must ask identically or a user will be
told two different things about the same workflow.
"""

from __future__ import annotations

from repkate_backend.shared.interactions import (
    from_connection,
    from_declared_input,
    from_missing_param,
    in_answer_order,
)


def test_a_step_parameter_asks_the_capability_s_own_question() -> None:
    item = from_missing_param(
        op_id="s3",
        field="phone_number_id",
        schema_property={"description": "Which number should this send from?"},
    )

    assert item.key == "s3.phone_number_id"
    assert item.question == "Which number should this send from?"
    assert item.section == "s3"
    # The validator's prose ("required input field 'x' has no mapping") is never
    # what a user reads.
    assert "mapping" not in item.question


def test_an_enum_becomes_a_dropdown_with_its_options() -> None:
    item = from_missing_param(
        op_id="s1", field="mode", schema_property={"enum": ["draft", "send"], "default": "draft"}
    )

    assert item.input_type == "dropdown"
    assert item.options == ["draft", "send"]
    assert item.default == "draft"


def test_a_parameter_with_no_description_still_reads_like_a_question() -> None:
    item = from_missing_param(op_id="s2", field="message_template_id", schema_property={})

    assert item.question == "Provide message template id."
    assert item.input_type == "text_input"


def test_a_declared_blank_uses_its_own_description() -> None:
    item = from_declared_input("gstin", {"label": "GSTIN", "description": "Your GST number."})

    assert (item.key, item.question, item.section) == ("inputs.gstin", "Your GST number.", "setup")


def test_a_blank_without_a_description_falls_back_to_its_label() -> None:
    assert from_declared_input("ca_whatsapp", {"label": "CA WhatsApp"}).question == (
        "Provide ca whatsapp."
    )


def test_a_connection_keeps_readiness_s_key_so_the_card_can_resolve_it() -> None:
    item = from_connection(key="connector_ref:gmail", label="Gmail")

    assert item.clarification_type == "connection"
    assert item.question == "Connect Gmail to continue."
    # The card resolves a connector by the last `:` segment — the key IS the
    # contract, so it must survive the translation untouched.
    assert item.key.split(":")[-1] == "gmail"


def test_a_connection_without_a_label_names_itself_from_the_key() -> None:
    assert from_connection(key="connector_ref:google_sheets").question == (
        "Connect Google Sheets to continue."
    )


def test_connections_are_asked_before_blanks_before_parameters() -> None:
    items = [
        from_missing_param(op_id="s1", field="mode", schema_property={}),
        from_declared_input("gstin", {}),
        from_connection(key="connector_ref:tally", label="Tally"),
    ]

    # Six values answered before "Tally isn't connected" is six wasted answers.
    assert [item.key for item in in_answer_order(items)] == [
        "connector_ref:tally",
        "inputs.gstin",
        "s1.mode",
    ]


def test_a_list_field_says_that_its_answer_is_a_list() -> None:
    """The bug this prevents: a field whose schema wanted an array was asked for
    as a plain text box, so no answer the user could type was ever valid — the
    plan came back "'42' is not of type 'array'" and the whole part was lost.

    The type is right there in the schema the question is built from.
    """
    item = from_missing_param(
        op_id="s4",
        field="system_stock",
        schema_property={"type": "array", "items": {"type": "string"}},
    )

    assert item.value_type == "array"
    # The WIDGET is still a text box — a comma-separated list is how a person
    # writes a list. `value_type` is about the value, not the control.
    assert item.input_type == "text_input"


def test_a_field_with_no_usable_type_is_still_a_string() -> None:
    """Unions (`["string", "null"]`) and missing types keep the old behaviour
    rather than inventing a shape nobody declared."""
    assert from_missing_param(op_id="s1", field="mode", schema_property={}).value_type == "string"
    assert (
        from_missing_param(
            op_id="s1", field="mode", schema_property={"type": ["string", "null"]}
        ).value_type
        == "string"
    )


def test_a_declared_input_carries_its_kind_through() -> None:
    assert from_declared_input("skus", {"kind": "array"}).value_type == "array"
    assert from_declared_input("gstin", {}).value_type == "string"
