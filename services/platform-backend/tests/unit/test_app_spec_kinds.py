"""app.v1.1 — semantic kinds, the feed variant, and the summary slot.

The point of a semantic kind is that it widens the model's VOCABULARY without
widening its freedom: every tag is an enum choice, and every choice is checked
against the bound path's declared type. These tests prove the checks — a wrong
tag is refused at design time, because the alternative is "₹NaN" rendered in
front of a business owner at read time.
"""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from repkate_backend.modules.workflow_app_service.spec.contracts import (
    FeedView,
    FieldSpec,
    SummarySpec,
    TableView,
    TrackerSection,
    Transformer,
    TransformOut,
)
from repkate_backend.modules.workflow_app_service.spec.validate import validate_section

#: A run that read WhatsApp messages and composed a digest — the shape that
#: motivated all three additions.
FACTS: dict[str, Any] = {
    "archetype": "tracker",
    "all_inputs": [],
    "subject_candidates": ["{{$.trigger.message_id}}"],
    "bindable_paths": {
        "{{$.steps.s_read.output.sender}}": "string",
        "{{$.steps.s_read.output.sent_at}}": "string",
        "{{$.steps.s_read.output.text}}": "string",
        "{{$.steps.s_read.output.amount}}": "number",
        "{{$.steps.s_digest.output.summary}}": "string",
    },
    "steps_that_could_be_stages": [],
    "steps_producing_files": [],
}

FIELDS = {
    "sender": "{{$.steps.s_read.output.sender}}",
    "sent_at": "{{$.steps.s_read.output.sent_at}}",
    "message": "{{$.steps.s_read.output.text}}",
    "amount": "{{$.steps.s_read.output.amount}}",
    "digest": "{{$.steps.s_digest.output.summary}}",
}


def _transformer() -> Transformer:
    return Transformer(out=TransformOut(subject="{{$.trigger.message_id}}", fields=dict(FIELDS)))


def _table(*columns: FieldSpec) -> TrackerSection:
    return TrackerSection(
        entity_label="Order",
        collection=TableView(
            columns=[FieldSpec(name="subject", label="Order", kind="subject"), *columns],
            empty_label="No orders yet.",
        ),
    )


def _codes(section: TrackerSection) -> list[str]:
    return [problem.code for problem in validate_section(section, _transformer(), facts=FACTS)]


# ── Semantic kinds ───────────────────────────────────────────────────────────


def test_a_kind_matching_its_binding_passes() -> None:
    section = _table(
        FieldSpec(name="amount", label="Amount", kind="currency"),
        FieldSpec(name="sender", label="From", kind="person"),
        FieldSpec(name="sent_at", label="Received", kind="timestamp"),
    )
    assert _codes(section) == []


def test_currency_on_a_string_is_refused_at_design_time() -> None:
    """The whole reason kinds are typed: 'currency' promises Indian-grouped rupees,
    and a string binding would render as garbage in front of a customer."""
    section = _table(FieldSpec(name="sender", label="Amount", kind="currency"))
    assert _codes(section) == ["kind_type_mismatch"]


def test_a_kind_on_a_field_the_transformer_does_not_keep_is_refused() -> None:
    section = _table(FieldSpec(name="ghost", label="Amount", kind="currency"))
    assert _codes(section) == ["kind_unbound"]


def test_the_untyped_floor_still_binds_anything() -> None:
    """`field` is the deterministic fallback — number or string, it renders
    plainly. Tightening it would break every spec authored before kinds."""
    section = _table(
        FieldSpec(name="amount", label="Amount", kind="field"),
        FieldSpec(name="sender", label="From", kind="field"),
    )
    assert _codes(section) == []


def test_an_unknown_kind_is_not_representable() -> None:
    """A kind outside the closed list dies in pydantic, before any validator —
    the model literally cannot invent a widget."""
    with pytest.raises(ValidationError):
        FieldSpec(name="amount", label="Amount", kind="sparkline")  # type: ignore[arg-type]


# ── Feed variant ─────────────────────────────────────────────────────────────


def _feed(**overrides: Any) -> TrackerSection:
    roles: dict[str, Any] = {"body": "message", "who": "sender", "when": "sent_at"}
    roles.update(overrides)
    return TrackerSection(
        entity_label="Message",
        collection=FeedView(empty_label="Nothing new today.", **roles),
    )


def test_a_slack_shaped_feed_passes() -> None:
    """Who / when / what — the case a table buries. No subject column, no
    columns at all: the roles are the whole row."""
    assert _codes(_feed()) == []


def test_a_feed_body_must_bind_to_words() -> None:
    assert _codes(_feed(body="amount")) == ["kind_type_mismatch"]


def test_a_feed_role_that_binds_nothing_is_refused() -> None:
    assert _codes(_feed(who="ghost")) == ["kind_unbound"]


def test_optional_feed_roles_may_be_omitted() -> None:
    """`when` falls back to the row's own updated_at; a source with no author
    simply shows none. Only the body is the point of a feed."""
    assert _codes(_feed(who=None, when=None)) == []


# ── Summary slot ─────────────────────────────────────────────────────────────


def test_a_summary_naming_a_textual_field_passes() -> None:
    section = _table(FieldSpec(name="amount", label="Amount", kind="currency"))
    section = section.model_copy(
        update={"summary": SummarySpec(field="digest", label="This morning's digest")}
    )
    assert _codes(section) == []


def test_a_summary_cannot_point_at_a_number() -> None:
    """The digest is computed prose from a compose or agent step. A number here
    means the model grabbed the wrong output."""
    section = _table(FieldSpec(name="amount", label="Amount", kind="currency"))
    section = section.model_copy(
        update={"summary": SummarySpec(field="amount", label="This morning's digest")}
    )
    assert _codes(section) == ["kind_type_mismatch"]


def test_a_summary_label_gets_the_same_vocabulary_check_as_everything_else() -> None:
    section = _table(FieldSpec(name="amount", label="Amount", kind="currency"))
    section = section.model_copy(
        update={"summary": SummarySpec(field="digest", label="Latest run output")}
    )
    assert _codes(section) == ["machine_vocabulary"]


# ── Backward compatibility ───────────────────────────────────────────────────


def test_a_spec_stored_before_v1_1_still_parses_and_validates() -> None:
    """Same grammar tag on purpose: every addition is optional-with-defaults,
    so the sections already in the database are untouched by this change."""
    stored = {
        "grammar": "app.v1",
        "archetype": "tracker",
        "entity_label": "Order",
        "collection": {
            "variant": "table",
            "columns": [{"name": "subject", "label": "Order", "kind": "subject"}],
            "empty_label": "No orders yet.",
        },
    }
    section = TrackerSection.model_validate(stored)
    assert section.summary is None
    assert validate_section(section, _transformer(), facts=FACTS) == []


# ── assemble: the model's decisions become the stored artifacts ─────────────


def _authoring(**overrides: Any) -> Any:
    from repkate_backend.modules.workflow_app_service.spec.agents.author import SectionAuthoring

    base: dict[str, Any] = {
        "entity_label": "Message",
        "subject": "{{$.trigger.message_id}}",
        "fields": dict(FIELDS),
        "columns": [FieldSpec(name="subject", label="Message", kind="subject")],
        "action_label": "Check now",
        "empty_label": "Nothing new today.",
    }
    base.update(overrides)
    return SectionAuthoring(**base)


def _assemble(authoring: Any) -> Any:
    from repkate_backend.modules.workflow_app_service.spec.agents.author import assemble

    section, _ = assemble(authoring, facts=FACTS)
    return section


def test_assemble_builds_a_feed_when_the_model_chose_one() -> None:
    section = _assemble(
        _authoring(view="feed", feed_body="message", feed_who="sender", feed_when="sent_at")
    )
    assert isinstance(section.collection, FeedView)
    assert section.collection.body == "message"
    assert section.collection.who == "sender"
    assert section.collection.empty_label == "Nothing new today."


def test_a_feed_without_a_body_falls_back_to_a_table() -> None:
    """Half a feed is not an error worth failing the design over — the floor is
    a table, and the validator judges what resulted."""
    section = _assemble(_authoring(view="feed", feed_body=None))
    assert isinstance(section.collection, TableView)


def test_a_summary_needs_both_its_parts() -> None:
    with_both = _assemble(
        _authoring(summary_field="digest", summary_label="This morning's note")
    )
    assert with_both.summary is not None
    assert with_both.summary.field == "digest"
    # A field with no label (or the reverse) is dropped, not half-rendered.
    assert _assemble(_authoring(summary_field="digest")).summary is None
    assert _assemble(_authoring(summary_label="Note")).summary is None
