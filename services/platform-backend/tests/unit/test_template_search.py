"""`rank_templates`: the server-side "does a ready-made piece do this?" match.

Share of the ASKED words covered, never share of the template; one overlapping
word is never a match; nothing below the floor surfaces.
"""

from __future__ import annotations

from typing import Any

from repkate_backend.modules.workflow_service.definition.models import WorkflowTemplate
from repkate_backend.modules.workflow_service.definition.repositories.templates import (
    rank_templates,
)


def _template(slug: str, name: str, description: str, tags: list[str]) -> WorkflowTemplate:
    return WorkflowTemplate(
        id=f"wftpl_{slug}", slug=slug, name=name, description=description,
        status="active", source="curated", version="1.0.0", workflow_json={},
        metadata_json={"tags": tags, "category": "people"}, portals_json={}, account_id=None,
    )


SHELF: list[Any] = [
    _template(
        "interview", "Interview Slot Offers on WhatsApp",
        "When a recruiter moves a candidate to the interview stage it offers slots.",
        ["recruiting", "interview", "candidate", "whatsapp"],
    ),
    _template(
        "hire", "New Hire Request Approval",
        "When a manager adds a new hire request to your hiring sheet it routes it.",
        ["hr", "hiring", "onboarding"],
    ),
    _template(
        "stock", "Tally Low Stock Reorder Alert",
        "Each morning it reads the closing stock of every item from Tally.",
        ["inventory", "alerts", "reorder"],
    ),
]


def test_ranks_by_share_of_asked_words_and_drops_the_unrelated():
    hits = rank_templates("offer interview slots to candidates", SHELF)
    assert [t.slug for t in hits] == ["interview"]


def test_one_overlapping_word_is_not_a_match():
    assert rank_templates("stock the new office kitchen", SHELF) == []


def test_stop_words_alone_match_nothing():
    assert rank_templates("I want to track the things", SHELF) == []


def test_a_quoted_name_is_that_template_first():
    hits = rank_templates(
        'Start this app with "Tally Low Stock Reorder Alert" — set that up first.', SHELF,
    )
    assert [t.slug for t in hits][0] == "stock"


def test_words_in_the_name_outrank_the_same_words_in_a_description():
    shelf = [
        *SHELF,
        _template(
            "whatsapp_reminders", "WhatsApp Payment Reminders",
            "Chases customers over WhatsApp.", ["payments"],
        ),
    ]
    hits = rank_templates("whatsapp reminders", shelf)
    assert hits[0].slug == "whatsapp_reminders"


def test_limit_and_order():
    hits = rank_templates("hiring candidate interview request", SHELF, limit=1)
    assert len(hits) == 1
    assert rank_templates("hiring candidate interview request", SHELF, limit=3)[0] is hits[0]
